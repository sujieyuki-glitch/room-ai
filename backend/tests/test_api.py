from io import BytesIO
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient
from PIL import Image

from room_ai.api import create_app
from room_ai.store import LocalStore


class ApiTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = LocalStore(directory.name)
        self.app = create_app(self.store, "test-secret")
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        response = self.client.post("/api/projects", json={"name": "  我的客厅  "})
        self.assertEqual(response.status_code, 201)
        self.id = response.json()["id"]
        self.url = f"/api/projects/{self.id}"

    def test_project_crud_and_private_access(self):
        self.assertEqual(self.client.get(self.url).json()["name"], "我的客厅")
        self.assertEqual(self.client.get("/api/projects").json()[0]["phase"], "New")
        with TestClient(self.app) as stranger:
            self.assertEqual(stranger.get(self.url).status_code, 404)
            self.assertEqual(stranger.get("/api/projects").json(), [])
        self.assertEqual(self.client.patch(self.url, json={"unknown": True}).status_code, 400)
        self.assertTrue(self.client.patch(self.url, json={"autopilot": True}).json()["autopilot"])
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_upload_normalizes_and_protects_image(self):
        data = BytesIO()
        Image.new("RGB", (1800, 900)).save(data, "PNG")
        response = self.client.post(self.url + "/photos", files={"photos": ("room.png", data.getvalue(), "image/png")})
        self.assertEqual(response.status_code, 201)
        photo = response.json()["photos"][0]
        self.assertEqual((photo["width"], photo["height"]), (1536, 768))
        url = "/api/files/" + photo["path"]
        self.assertEqual(self.client.get(url).headers["content-type"], "image/jpeg")
        with TestClient(self.app) as stranger:
            self.assertEqual(stranger.get(url).status_code, 404)
        self.assertEqual(self.client.delete(self.url + "/photos/" + photo["id"]).json()["photos"], [])

    def test_tasks_persist_and_unknown_task_returns_404(self):
        self.store.mutate_project(self.id, lambda project: project["tasks"].append({"id": "task", "done": False}))
        response = self.client.patch(self.url + "/tasks/task", json={"done": True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.client.get(self.url).json()["tasks"][0]["done"])
        self.assertEqual(self.client.patch(self.url + "/tasks/missing", json={"done": True}).status_code, 404)

    def test_sse_replays_after_last_event_id(self):
        import asyncio

        self.store.append_event(self.id, {"type": "run_started"})
        self.store.append_event(self.id, {"type": "run_finished"})
        cookie = self.client.cookies.get("room_ai_owner")

        async def read_event():
            received = asyncio.Event()
            frames = []

            async def receive():
                await received.wait()
                return {"type": "http.disconnect"}

            async def send(message):
                frames.append(message)
                if b"id: 2" in message.get("body", b""):
                    received.set()

            scope = {
                "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
                "http_version": "1.1", "method": "GET", "scheme": "http",
                "path": self.url + "/events", "query_string": b"after=0",
                "headers": [(b"cookie", f"room_ai_owner={cookie}".encode()),
                            (b"last-event-id", b"1")],
                "server": ("testserver", 80), "client": ("127.0.0.1", 12345),
            }
            await asyncio.wait_for(self.app(scope, receive, send), timeout=3)
            return frames

        frames = asyncio.run(read_event())
        self.assertEqual(frames[0]["status"], 200)
        body = b"".join(frame.get("body", b"") for frame in frames)
        self.assertNotIn(b"id: 1", body)
        self.assertIn(b"id: 2", body)
        self.assertIn(b"run_finished", body)

    def test_chinese_mock_journey_waits_and_resumes(self):
        import time

        headers = {"x-room-ai-locale": "zh-CN"}
        brief = {"style": [], "description": "暖色", "colors": [], "avoid": [], "budget": 50,
                 "rental": False, "keep": [], "mustHave": [], "roomType": "living_room"}
        self.assertEqual(self.client.patch(self.url, json={"brief": brief}).status_code, 200)
        data = BytesIO()
        Image.new("RGB", (32, 32)).save(data, "JPEG")
        self.assertEqual(self.client.post(self.url + "/photos", files={
            "photos": ("room.jpg", data.getvalue(), "image/jpeg"),
        }).status_code, 201)

        def wait():
            for _ in range(100):
                project = self.client.get(self.url).json()
                if not project["running"]:
                    return project
                time.sleep(0.01)
            self.fail("Agent did not finish")

        with self.client:
            self.assertEqual(self.client.post(self.url + "/messages", headers=headers,
                                              json={"text": "开始设计"}).status_code, 202)
            pending = wait()["pending"]
            self.assertIn("设计方向", pending["question"])
            self.assertEqual(self.client.post(self.url + "/answer", headers=headers, json={
                "questionId": pending["id"], "answer": pending["options"][0],
            }).status_code, 202)
            project = wait()
        self.assertTrue(project["goal"]["met"])
        self.assertIsNone(project["pending"])
        self.assertEqual([render["kind"] for render in project["renders"]], ["inspiration", "shoppable"])
        self.assertLessEqual(project["shoppingList"]["total"], 50)
        self.assertEqual([run["status"] for run in project["runs"]], ["awaiting_user", "done"])


    def test_stop_cancels_inflight_design_and_records_status(self):
        import time
        from unittest.mock import patch

        brief = {"style": ["Cozy"], "description": "", "colors": [], "avoid": [], "budget": 100,
                 "rental": True, "keep": [], "mustHave": []}
        self.assertEqual(self.client.patch(self.url, json={"brief": brief}).status_code, 200)
        data = BytesIO()
        Image.new("RGB", (8, 8)).save(data, "JPEG")
        self.assertEqual(self.client.post(self.url + "/photos", files={
            "photos": ("room.jpg", data.getvalue(), "image/jpeg"),
        }).status_code, 201)
        with patch.dict("os.environ", {"ROOM_AI_MOCK_STEP_SECONDS": "0.5"}):
            with self.client:
                response = self.client.post(self.url + "/messages", json={"text": "Start"})
                self.assertEqual(response.status_code, 202)
                for _ in range(50):
                    if any(e["type"] == "tool_call" for e in self.store.list_events(self.id)):
                        break
                    time.sleep(0.01)
                else:
                    self.fail("Agent did not enter a tool step")
                self.assertEqual(self.client.post(self.url + "/stop").status_code, 204)
                for _ in range(50):
                    project = self.client.get(self.url).json()
                    if not project["running"]:
                        break
                    time.sleep(0.01)
                else:
                    self.fail("Stop did not cancel the active run")
        self.assertEqual(project["runs"][-1]["status"], "stopped")
        self.assertIsNone(project["room"])
        self.assertEqual(project["renders"], [])

    def test_legacy_projects_archive_prices_and_convert_room_dimensions(self):
        self.assertEqual(self.client.get(self.url).json()["currency"], "CNY")

        def legacy(project):
            project.pop("currency")
            project["brief"] = {"style": ["Cozy"], "description": "", "colors": [], "avoid": [],
                                "rental": True, "keep": [], "mustHave": [], "budget": 100, "intensity": "refresh"}
            project["room"] = {"summary": "Legacy room", "confirmed": True, "questions": [],
                               "dimensions": {"widthFt": 10, "lengthFt": 8, "source": "estimated"}}
            project["shoppingList"] = {"total": 90, "budget": 100, "lines": [], "breakdown": [], "warnings": []}
            project["catalog"] = [{"id": "old-cad"}]
            project["renders"] = [
                {"id": "inspiration", "kind": "inspiration", "critique": None},
                {"id": "product", "kind": "shoppable", "critique": None},
            ]
            project["chosenRenderId"] = "product"

        self.store.mutate_project(self.id, legacy)
        saved = self.client.get(self.url).json()
        self.assertEqual(saved["currency"], "CNY")
        self.assertIsNone(saved["brief"]["budget"])
        self.assertTrue(saved["budgetNeedsConfirmation"])
        self.assertIsNone(saved["shoppingList"])
        self.assertEqual(saved["catalogCount"], 0)
        self.assertEqual(saved["room"]["dimensions"], {"widthCm": 304.8, "lengthCm": 243.84, "source": "estimated"})
        self.assertEqual([r["id"] for r in saved["renders"]], ["inspiration"])
        self.assertNotIn("marketArchive", saved)
        self.assertEqual(self.store.get_project(self.id)["marketArchive"][0]["shoppingList"]["total"], 90)
        self.assertEqual(self.client.post(self.url+"/messages", json={"text": "Continue"}).status_code, 409)
        changed = self.client.patch(self.url, json={"brief": {**saved["brief"], "budget": 1200}})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json()["brief"]["budget"], 1200)
        self.assertFalse(changed.json().get("budgetNeedsConfirmation", False))
        self.assertEqual(len(self.store.get_project(self.id)["marketArchive"]), 1)
