import asyncio
import json
import os
from pathlib import Path

import httpx

from .services import Services

MODEL = "text-embedding-3-small"
DIMENSIONS = 384
CORPUS = Path(__file__).with_name("knowledge.json")
CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS room_ai_knowledge (
    id text PRIMARY KEY,
    topic text NOT NULL,
    document jsonb NOT NULL,
    embedding vector(384) NOT NULL
)
"""


async def embed(service, texts):
    result = await service.openai("embeddings", json={
        "model": MODEL, "dimensions": DIMENSIONS, "input": texts,
    }, timeout=15)
    return [row["embedding"] for row in sorted(result["data"], key=lambda row: row["index"])]


async def retrieve(service, query, room_type, locale, limit=4):
    dsn = os.getenv("ROOM_AI_KNOWLEDGE_DSN")
    if not dsn:
        return []
    from psycopg import AsyncConnection
    from psycopg.rows import dict_row

    vector = json.dumps((await embed(service, [query]))[0])
    async with await AsyncConnection.connect(dsn, connect_timeout=5, row_factory=dict_row) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(
                """SELECT id, document, embedding <=> %s::vector AS distance
                   FROM room_ai_knowledge
                   WHERE topic = %s OR topic = 'general'
                   ORDER BY distance, id LIMIT %s""",
                (vector, room_type, limit),
            )
            rows = await cursor.fetchall()
    return [
        {"id": row["id"], "title": row["document"][locale]["title"],
         "content": row["document"][locale]["content"], "source": "Room AI Design Notes"}
        for row in rows if row["distance"] < 0.65
    ]


def evidence_for(direction, available):
    by_id = {chunk["id"]: chunk for chunk in available}
    ids = dict.fromkeys(item for item in direction.pop("evidenceIds", []) if isinstance(item, str))
    return [{field: by_id[item][field] for field in ("id", "title", "source", "content")}
            for item in ids if item in by_id]


async def index_corpus(service, dsn, docs):
    from psycopg import AsyncConnection
    from psycopg.types.json import Jsonb

    vectors = await embed(service, [
        f"{doc['en']['title']}\n{doc['en']['content']}\n{doc['zh-CN']['title']}\n{doc['zh-CN']['content']}"
        for doc in docs
    ])
    if len(vectors) != len(docs):
        raise RuntimeError("Embedding response does not match the corpus")
    async with await AsyncConnection.connect(dsn, connect_timeout=5) as connection:
        await connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await connection.execute(CREATE_TABLE)
        async with connection.cursor() as cursor:
            await cursor.executemany(
                """INSERT INTO room_ai_knowledge(id, topic, document, embedding) VALUES (%s,%s,%s,%s::vector)
                   ON CONFLICT (id) DO UPDATE SET topic=EXCLUDED.topic, document=EXCLUDED.document,
                    embedding=EXCLUDED.embedding""",
                [(doc["id"], doc["topic"], Jsonb(doc), json.dumps(vector)) for doc, vector in zip(docs, vectors)],
            )
            await cursor.execute("DELETE FROM room_ai_knowledge WHERE id != ALL(%s)", ([doc["id"] for doc in docs],))
    return len(docs)


async def ingest():
    docs = json.loads(CORPUS.read_text(encoding="utf-8-sig"))
    async with httpx.AsyncClient() as client:
        count = await index_corpus(Services(client), os.environ["ROOM_AI_KNOWLEDGE_DSN"], docs)
    print(f"Indexed {count} design notes")


if __name__ == "__main__":
    asyncio.run(ingest())
