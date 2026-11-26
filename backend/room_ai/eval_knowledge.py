import asyncio
import json
import os
from statistics import mean
from time import perf_counter

import httpx

from .knowledge import retrieve
from .services import Services

CASES = [
    ("en", "living_room", "Place a chair and directional reading light near the living room window", {"living-reading"}),
    ("zh-CN", "bedroom", "卧室床上用盖毯和床罩，避开暖气，确认床垫尺寸", {"bedroom-layer"}),
    ("en", "living_dining", "Open living and dining zones share colors and keep a path behind the dining chairs", {"zones"}),
    ("zh-CN", "bathroom", "浴室可清洗的毛巾、浴室垫和浴帘", {"bathroom-textiles"}),
    ("zh-CN", "other", "租房不能打孔，想加插电式台灯来阅读，避免电线穿过通道", {"rental-light"}),
]


def score(found, expected):
    position = next((i + 1 for i, item in enumerate(found) if item in expected), None)
    return {"recall": len(set(found) & expected) / len(expected),
            "reciprocalRank": 1 / position if position else 0}


async def main():
    if not os.getenv("ROOM_AI_KNOWLEDGE_DSN"):
        raise SystemExit("Set ROOM_AI_KNOWLEDGE_DSN and ingest the design notes first.")
    rows = []
    async with httpx.AsyncClient() as client:
        service = Services(client)
        for locale, room, query, expected in CASES:
            start = perf_counter()
            hits = await retrieve(service, query, room, locale)
            ids = [hit["id"] for hit in hits]
            rows.append({"locale": locale, "query": query, "expected": sorted(expected), "returned": ids,
                         "latencyMs": round((perf_counter() - start) * 1000), **score(ids, expected)})
    print(json.dumps({"recallAt4": mean(row["recall"] for row in rows),
                      "mrrAt4": mean(row["reciprocalRank"] for row in rows),
                      "meanLatencyMs": mean(row["latencyMs"] for row in rows),
                      "cases": rows}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
