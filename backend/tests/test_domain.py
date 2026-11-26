from tempfile import TemporaryDirectory
from unittest import TestCase

from room_ai.domain import bump, create_project, goal_check, is_stale, project_view
from room_ai.store import LocalStore


class DomainTests(TestCase):
    def test_upstream_change_invalidates_transitive_dependents(self):
        project = create_project("owner", "My room")
        project["brief"] = {"intensity": "refresh", "budget": 120}
        bump(project, "brief")
        project["directions"] = [{"id": "direction", "name": "Warm"}]
        bump(project, "directions")
        project["renders"] = [{"kind": "inspiration", "prompt": "internal"}]
        bump(project, "inspiration")
        self.assertFalse(is_stale(project, "inspiration"))
        bump(project, "brief")
        self.assertTrue(is_stale(project, "inspiration"))
        self.assertNotIn("prompt", project_view(project)["renders"][0])

    def test_shoppable_render_is_optional(self):
        project = create_project("owner", "My room")
        project.update(
            room={"summary": "Room", "confirmed": True},
            brief={"intensity": "refresh", "budget": 120},
            directions=[{"id": "direction", "name": "Warm"}],
            selectedDirectionId="direction",
            renders=[{"kind": "inspiration", "critique": {"pass": True}}],
            shoppingList={"lines": [{"id": "item"}], "total": 100},
            tasks=[{"id": "task"}],
        )
        self.assertTrue(goal_check(project)["met"])
        project["shoppingList"]["total"] = 121
        self.assertFalse(goal_check(project)["met"])


class StoreTests(TestCase):
    def test_reload_project_and_events(self):
        with TemporaryDirectory() as directory:
            store = LocalStore(directory)
            project = create_project("owner", "客厅")
            store.save_project(project)
            store.mutate_project(project["id"], lambda item: item.update(autopilot=True))
            store.append_event(project["id"], {"type": "run_started"})
            store.append_event(project["id"], {"type": "run_finished"})

            reopened = LocalStore(directory)
            self.assertTrue(reopened.list_projects("owner")[0]["autopilot"])
            self.assertEqual(reopened.list_projects("other"), [])
            self.assertEqual(reopened.list_events(project["id"], after=1),
                             [{"type": "run_finished", "seq": 2}])
            with self.assertRaises(ValueError):
                reopened.file_path(project["id"], "../photo.jpg")
