import asyncio
import json
import os
from unittest import TestCase, skipUnless

from room_ai.eval_knowledge import score
from room_ai.knowledge import CORPUS, DIMENSIONS, index_corpus, retrieve


class Fixtures:
    async def openai(self, route, *, json, timeout):
        assert route == "embeddings"
        inputs = json["input"]
        values = []
        for index, text in enumerate(inputs):
            vector = [0.0] * DIMENSIONS
            vector[index if len(inputs) > 1 else 2] = 1.0
            values.append({"index": index, "embedding": vector})
        return {"data": list(reversed(values))}


class KnowledgeTests(TestCase):
    def test_retrieval_metrics(self):
        self.assertEqual(score(["x", "y"], {"y", "z"}), {"recall": 0.5, "reciprocalRank": 0.5})

    @skipUnless(os.getenv("ROOM_AI_KNOWLEDGE_TEST_DSN"), "Dedicated pgvector test database unavailable")
    def test_ingest_and_rank_localized_chunks(self):
        # Only point this test at an isolated database; indexing replaces this app's corpus.
        from unittest.mock import patch

        dsn = os.environ["ROOM_AI_KNOWLEDGE_TEST_DSN"]
        docs = json.loads(CORPUS.read_text(encoding="utf-8-sig"))
        service = Fixtures()
        self.assertEqual(asyncio.run(index_corpus(service, dsn, docs)), len(docs))
        with patch.dict(os.environ, {"ROOM_AI_KNOWLEDGE_DSN": dsn}):
            hits = asyncio.run(retrieve(service, "窗边阅读角", "living_room", "zh-CN"))
        self.assertEqual([hit["id"] for hit in hits], ["living-reading"])
        self.assertEqual(hits[0]["title"], "布置小型阅读角")
