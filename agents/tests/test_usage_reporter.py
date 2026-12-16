import asyncio
import unittest
from uuid import uuid4
from unittest.mock import AsyncMock

from luxiango_agents.usage import UsageMiddleware, current_usage, TokenUsageCallback
from luxiango_agents.usage_reporter import RedisUsageReporter, storage_fingerprint
from luxiango_agents.config import Settings


class Reporter:
    def __init__(self):
        self.reports = []

    async def report(self, request_id, report):
        self.reports.append((request_id, report))


class UsageReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_storage_health_distinguishes_database_namespace_and_connection_failure(self):
        reporter = RedisUsageReporter(Settings(_env_file=None, redis_database=6, redis_password="private"))
        original = reporter.redis
        reporter.redis = AsyncMock()
        try:
            health = await reporter.health()
            self.assertEqual(health["status"], "ok")
            self.assertEqual(health["store_fingerprint"], storage_fingerprint("localhost", 6379, 6, ""))
            self.assertNotEqual(health["store_fingerprint"], storage_fingerprint("localhost", 6379, 0, ""))
            self.assertNotEqual(health["store_fingerprint"], storage_fingerprint("localhost", 6379, 6, "other:"))
            self.assertNotIn("private", str(health))
            reporter.redis.ping.side_effect = ConnectionError("unavailable")
            self.assertEqual((await reporter.health())["status"], "unavailable")
        finally:
            await original.aclose()

    async def test_reports_known_zero_and_unknown_tokens_as_different_values(self):
        for reported in (True, False):
            reporter = Reporter()

            async def app(scope, receive, send):
                usage = current_usage.get()
                if reported:
                    usage.add_tokens("run", 0)
                await send({"type": "http.response.body", "body": b"event: done\ndata: {}\n\n"})

            async def noop(*args): pass
            scope = {"type": "http", "method": "POST", "path": "/internal/v1/chat/stream",
                     "luxiango_usage_authorized": True, "headers": [(b"x-request-id", str(uuid4()).encode())]}
            await UsageMiddleware(app, reporter, "fixture")(scope, noop, noop)
            self.assertEqual(len(reporter.reports), 1)
            self.assertEqual(reporter.reports[0][1]["token_reported"], reported)
            self.assertFalse(reporter.reports[0][1]["partial"])
            self.assertNotIn("search_count", reporter.reports[0][1])

    async def test_untrusted_requests_cannot_overwrite_an_internal_usage_snapshot(self):
        reporter = Reporter()
        async def app(scope, receive, send): pass
        async def noop(*args): pass
        await UsageMiddleware(app, reporter)({"type": "http", "method": "POST", "path": "/internal/v1/chat/stream",
            "headers": [(b"x-request-id", str(uuid4()).encode())]}, noop, noop)
        self.assertEqual(reporter.reports, [])

    async def test_cancelled_response_still_reports_consumed_tokens_once(self):
        reporter = Reporter()
        entered = asyncio.Event()
        async def app(scope, receive, send):
            current_usage.get().add_tokens("run", 12)
            entered.set()
            await asyncio.sleep(10)
        async def noop(*args): pass
        task = asyncio.create_task(UsageMiddleware(app, reporter)({"type": "http", "method": "POST",
            "path": "/internal/v1/chat/stream", "luxiango_usage_authorized": True,
            "headers": [(b"x-request-id", str(uuid4()).encode())]}, noop, noop))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertEqual(len(reporter.reports), 1)
        self.assertEqual(reporter.reports[0][1]["total_token"], 12)
        self.assertTrue(reporter.reports[0][1]["partial"])

    async def test_missing_usage_in_one_model_run_marks_report_partial(self):
        reporter = Reporter()
        async def app(scope, receive, send):
            await TokenUsageCallback().on_chat_model_start({}, [], run_id="missing")
            current_usage.get().add_tokens("known", 3)
            await send({"type": "http.response.body", "body": b"event: done\ndata: {}\n\n"})
        async def noop(*args): pass
        await UsageMiddleware(app, reporter)({"type": "http", "method": "POST", "path": "/internal/v1/chat/stream",
            "luxiango_usage_authorized": True, "headers": [(b"x-request-id", str(uuid4()).encode())]}, noop, noop)
        self.assertTrue(reporter.reports[0][1]["partial"])
