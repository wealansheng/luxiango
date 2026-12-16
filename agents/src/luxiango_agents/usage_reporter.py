"""Short-lived internal usage snapshots. Conversation content is never included."""
import asyncio
import json
import logging
from hashlib import sha256

from redis.asyncio import Redis

from .config import Settings

logger = logging.getLogger("luxiango.usage")


def storage_fingerprint(host: str, port: int, database: int, namespace: str) -> str:
    host = host.strip().lower()
    if host in {"localhost", "::1", "[::1]"}:
        host = "127.0.0.1"
    return sha256(f"{host}|{port}|{database}|{namespace}".encode()).hexdigest()


class RedisUsageReporter:
    def __init__(self, settings: Settings):
        self.namespace = settings.redis_namespace
        self.fingerprint = storage_fingerprint(settings.redis_host, settings.redis_port,
                                               settings.redis_database, settings.redis_namespace)
        self.redis = Redis(host=settings.redis_host, port=settings.redis_port,
                           password=settings.redis_password.get_secret_value() or None,
                           db=settings.redis_database, socket_connect_timeout=1, socket_timeout=1)

    async def report(self, request_id: str, report: dict) -> None:
        try:
            async with asyncio.timeout(2):
                await self.redis.set(f"{self.namespace}lx:usage:{request_id}", json.dumps(report), ex=86400)
        except Exception:
            # Missing usage remains explicitly unknown in MySQL; no content or credentials in logs.
            logger.warning("usage_report_unavailable request_id=%s", request_id)

    async def close(self):
        await self.redis.aclose()

    async def health(self) -> dict:
        try:
            async with asyncio.timeout(2):
                await self.redis.ping()
            status = "ok"
        except Exception:
            status = "unavailable"
        # Compare destinations without disclosing addresses, passwords or namespace values.
        return {"status": status, "store_fingerprint": self.fingerprint}
