"""Concurrent, bounded, read-only probing of configured nodes."""

from __future__ import annotations

import asyncio
import copy
import logging
import time

import httpx

from local_llm_radar import __version__
from local_llm_radar.config import Settings, configured_secrets, public_node_auth
from local_llm_radar.demo import demo_snapshots
from local_llm_radar.gpu import fetch_gpu_info
from local_llm_radar.models import GPUInfo, NodeSnapshot, clean_error, utc_iso
from local_llm_radar.probes import probe_node

logger = logging.getLogger("local_llm_radar")

DEFAULT_CACHE_SECONDS = 1.0


class Radar:
    """Owns probe state so failures do not erase the last known success."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        demo: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not demo and settings is None:
            raise ValueError("settings are required unless demo mode is enabled")
        self.settings = settings
        self.demo = demo
        self._transport = transport

        self._snapshots: list[NodeSnapshot] = []
        self._by_name: dict[str, NodeSnapshot] = {}
        self._lock = asyncio.Lock()
        self._last_refresh = 0.0
        self._cache_seconds = DEFAULT_CACHE_SECONDS

    async def snapshots(self, force: bool = False) -> list[NodeSnapshot]:
        """Return a cached snapshot set, refreshing concurrently when needed."""

        if self.demo:
            return demo_snapshots()

        if (
            not force
            and self._snapshots
            and (time.monotonic() - self._last_refresh) < self._cache_seconds
        ):
            return copy.deepcopy(self._snapshots)

        async with self._lock:
            if (
                not force
                and self._snapshots
                and (time.monotonic() - self._last_refresh) < self._cache_seconds
            ):
                return copy.deepcopy(self._snapshots)

            self._snapshots = await self._probe_all()
            self._by_name = {snapshot.name: snapshot for snapshot in self._snapshots}
            self._last_refresh = time.monotonic()

        online = sum(1 for snapshot in self._snapshots if snapshot.status == "online")
        logger.info("checked %d node(s); %d online", len(self._snapshots), online)
        return copy.deepcopy(self._snapshots)

    async def _probe_all(self) -> list[NodeSnapshot]:
        assert self.settings is not None
        settings = self.settings
        secrets = configured_secrets(settings)
        timeout_seconds = settings.request_timeout_seconds
        timeout = httpx.Timeout(
            timeout_seconds,
            connect=min(timeout_seconds, 2.0),
            pool=timeout_seconds,
        )
        limits = httpx.Limits(
            max_connections=max(4, settings.max_concurrency * 2),
            max_keepalive_connections=max(2, settings.max_concurrency),
        )
        semaphore = asyncio.Semaphore(settings.max_concurrency)

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            transport=self._transport,
            limits=limits,
            headers={"User-Agent": f"local-llm-radar/{__version__}"},
        ) as client:

            async def bounded(node):  # type: ignore[no-untyped-def]
                async with semaphore:
                    return await self._probe_one(client, node, secrets)

            results = await asyncio.gather(
                *(bounded(node) for node in settings.nodes),
                return_exceptions=True,
            )

        snapshots: list[NodeSnapshot] = []
        for node, result in zip(settings.nodes, results, strict=True):
            if isinstance(result, BaseException):
                logger.warning("unexpected probe failure for node %s", node.name)
                snapshots.append(
                    NodeSnapshot(
                        name=node.name,
                        base_url=node.base_url,
                        protocol=node.type,
                        status="offline",
                        error=clean_error(
                            f"unexpected probe failure: {type(result).__name__}",
                            secrets,
                        ),
                        checked_at=utc_iso(),
                        auth=public_node_auth(node),
                    )
                )
            else:
                snapshots.append(result)
        return snapshots

    async def _probe_one(self, client, node, secrets):  # type: ignore[no-untyped-def]
        previous = self._by_name.get(node.name)
        gpu = None
        try:
            if node.agent_url:
                probe_result, gpu_result = await asyncio.gather(
                    probe_node(client, node, secrets),
                    fetch_gpu_info(client, node.agent_url, secrets),
                    return_exceptions=True,
                )
                if isinstance(probe_result, BaseException):
                    raise probe_result
                snapshot = probe_result
                if isinstance(gpu_result, BaseException):
                    logger.warning("unexpected GPU agent failure for node %s", node.name)
                    gpu = GPUInfo(available=False, error="GPU agent check failed")
                else:
                    gpu = gpu_result
            else:
                snapshot = await probe_node(client, node, secrets)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("unexpected probe failure for node %s", node.name)
            snapshot = NodeSnapshot(
                name=node.name,
                base_url=node.base_url,
                protocol=node.type,
                status="offline",
                error="unexpected probe failure",
                checked_at=utc_iso(),
                auth=public_node_auth(node),
            )

        snapshot.gpu = gpu
        if snapshot.last_success_at is None and previous is not None:
            snapshot.last_success_at = previous.last_success_at
        return snapshot
