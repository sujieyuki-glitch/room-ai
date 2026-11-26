import asyncio
import json
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image

from room_ai.agent import execute_graph
from room_ai.design_tools import DesignTools, ToolRejected
from room_ai.domain import add_message, bump, create_project, goal_check
from room_ai.knowledge import evidence_for
from room_ai.store import LocalStore


class ScriptedServices:
    def __init__(self, actions, data):
        self.actions = iter(actions)
        self.calls = 0
        self.data = data
        self.product = {"id": "ikea-1", "category": "rug", "name": "Mock rug", "price": 25,
                        "size": "", "type": "rug", "colour": "cream", "image": "https://www.ikea.com/rug.png",
                        "url": "https://www.ikea.com/rug", "fit": None}

    async def respond(self, instructions, history, tools):
        if self.calls:
            assert history[-1]["type"] == "function_call_output"
            assert history[-2]["call_id"] == history[-1]["call_id"]
            assert history[-3]["type"] == "reasoning"
        name, args = next(self.actions)
        if name == "select_direction":
            args = {"directionId": self.project()["directions"][-1]["id"], "reason": "Best fit"}
        if name == "critique_render":
            args = {"renderId": self.project()["renders"][-1]["id"]}
        self.calls += 1
        return {"output": [{"type": "reasoning", "id": "rs_123", "encrypted_content": "test", "summary": []},
                           {"type": "function_call", "name": name, "call_id": f"call_{self.calls}",
                            "arguments": json.dumps(args)}]}

    async def structured(self, label, schema, prompt, locale, images, fast):
        if label == "directions":
            return {"directions": [{"name": "Natural room", "summary": "Neutral and warm",
                                     "palette": [], "materials": [], "moves": [], "rationale": "Keeps circulation clear",
                                     "estimatedCost": 25, "renderPrompt": "Use cream textiles"}]}
        if label == "critique":
            assert len(images) >= 2
            return {"structure": 8, "productFidelity": 8, "designQuality": 8, "briefFit": 8,
                    "issues": [], "fixInstructions": ""}
        if label == "makeover_tasks":
            return {"tasks": [{"key": "prep", "title": "Measure", "detail": "Check doorway clearance",
                               "phase": "prep", "dependsOn": [], "productId": None, "minutes": 10}]}
        raise AssertionError(label)

    async def search(self, query, category):
        assert category == "rug"
        return [self.product]

    async def product_image(self, url, index):
        return "rug.png", self.data, "image/png"

    async def edit(self, images, prompt, size):
        return self.data, "fixture-image"


class AgentTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = LocalStore(temp.name)
        self.project = create_project("owner", "Example")
        p = self.project
        p["brief"] = {"roomType": "living_room", "budget": 60, "intensity": "refresh", "rental": True,
                      "avoid": ["black"], "mustHave": ["地毯"], "keep": [], "description": "Refresh",
                      "style": [], "colors": [], "functions": ["Relax"]}
        p["room"] = {"roomType": "living_room", "summary": "Small living room", "confirmed": True,
                     "questions": [], "bedSize": "unknown", "lampSurfaces": 1}
        bump(p, "brief")
        bump(p, "room")
        photo = BytesIO()
        Image.new("RGB", (8, 8)).save(photo, "PNG")
        self.data = photo.getvalue()
        path = self.store.put_file(p["id"], "room.png", self.data)
        p["photos"].append({"id": "ph", "path": path, "width": 8, "height": 8, "kind": "room"})
        add_message(p, "user", "Refresh the room", "run")
        self.store.save_project(p)
        self.run_state = {"project_id": p["id"], "run_id": "run", "locale": "en",
                          "text": "Refresh the room", "answer_to": None}

    def test_scripted_provider_completes_live_tool_chain(self):
        line = {"productId": "ikea-1", "qty": 1, "placement": "Under the sofa",
                "why": "Anchors seating", "impact": "high"}
        actions = [
            ("generate_design_plan", {"count": 1}), ("select_direction", {}),
            ("render_concept", {}), ("critique_render", {}),
            ("search_products", {"queries": [{"query": "cream rug", "category": "rug"}]}),
            ("optimize_budget", {"items": [{**line, "qty": 4}], "strategy": "Try multiple rugs"}),
            ("optimize_budget", {"items": [line], "strategy": "Buy one rug"}),
            ("generate_room_image", {}), ("critique_render", {}), ("create_tasks", {}),
            ("finish", {"summary": "Design complete", "goalMet": True}),
        ]
        provider = ScriptedServices(actions, self.data)
        provider.project = lambda: self.store.get_project(self.project["id"])
        events = []
        result = asyncio.run(execute_graph(self.store, self.run_state,
                             lambda _, event, summary, **extra: events.append((event, summary, extra)), provider))
        self.assertEqual(result, ("running", len(actions), len(actions)))
        current = provider.project()
        self.assertTrue(goal_check(current)["met"])
        self.assertEqual([item["kind"] for item in current["renders"]], ["inspiration", "shoppable"])
        self.assertEqual(current["shoppingList"]["total"], 25)
        self.assertEqual(sum(task["phase"] == "purchase" for task in current["tasks"]), 1)
        self.assertTrue(any(event == "tool_result" and extra.get("ok") is False and "exceeds budget" in summary
                            for event, summary, extra in events))

    def test_budget_increase_requires_persisted_approval(self):
        tools = DesignTools(self.store, self.run_state, None)
        with self.assertRaises(ToolRejected) as rejected:
            asyncio.run(tools.execute("update_project", {"brief": {"budget": 120}, "userQuote": "Refresh"}))
        self.assertIsNotNone(rejected.exception.approval)
        self.assertEqual(tools.project["brief"]["budget"], 60)
        self.store.mutate_project(self.project["id"], lambda p: p["approvals"].append({
            "key": rejected.exception.approval, "granted": True,
        }))
        asyncio.run(tools.execute("update_project", {"brief": {"budget": 120}}))
        self.assertEqual(tools.project["brief"]["budget"], 120)

    def test_references_are_deduplicated_and_bound_to_retrieval(self):
        chunk = {"id": "walkway", "title": "Clear circulation", "source": "Design notes", "content": "..."}
        direction = {"evidenceIds": ["missing", "walkway", "walkway"]}
        self.assertEqual(evidence_for(direction, [chunk]), [chunk])
        self.assertNotIn("evidenceIds", direction)
