import asyncio
import time
import unittest

from langchain_core.messages import AIMessage

from luxiango_agents.graph import ChatGraph
from luxiango_agents.schemas import ChatRequest
from luxiango_agents.config import Settings
from luxiango_agents.streaming import text_chunks, text_deltas
from test_stages import ScriptedAgents
from luxiango_agents.tools import create_tools
from unittest.mock import AsyncMock


class ChunkTests(unittest.TestCase):
    def test_unicode_and_markdown_roundtrip_without_splitting_joined_characters(self):
        text = "南宁**振华苑** → 金湖广场 👨‍👩‍👧‍👦👍🏽🇨🇳 e\u0301\n"
        chunks = list(text_chunks(text))
        self.assertEqual("".join(chunks), text)
        for cluster in ("👨‍👩‍👧‍👦", "👍🏽", "🇨🇳", "e\u0301"):
            self.assertIn(cluster, chunks)
        self.assertLessEqual(len(list(text_chunks("中文" * 8000))), 240)


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_delta_arrives_before_the_last_and_can_be_cancelled(self):
        observed = []
        async for delta in text_deltas("逐字流式展示"):
            observed.append((time.monotonic(), delta))
        self.assertEqual("".join(text for _, text in observed), "逐字流式展示")
        self.assertGreater(observed[-1][0] - observed[0][0], .04)
        stream = text_deltas("后续文字不会在取消后继续发送")
        self.assertEqual(await anext(stream), "后")
        await stream.aclose()
        with self.assertRaises(StopAsyncIteration): await anext(stream)

    async def test_graph_releases_only_reviewed_text_as_multiple_deltas_without_duplication(self):
        approved = "南宁的回复已经核验，现在逐步展示。"
        reviewer = AsyncMock()
        reviewer.review_general.return_value = True
        model = ScriptedAgents(plan=[AIMessage(content="PRIVATE PLANNING")], answer=[AIMessage(content=approved)])
        graph = ChatGraph(model, create_tools(AsyncMock()), Settings(_env_file=None), reply_reviewer=reviewer)
        chunks = [delta async for delta in graph.stream(ChatRequest(messages=[], message="你好"))]
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(chunks), approved)
        self.assertNotIn("PRIVATE", "".join(chunks))
        self.assertEqual(reviewer.review_general.await_count, 1)
        self.assertEqual(len(graph.checkpointer.storage), 0)
