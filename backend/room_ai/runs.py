import asyncio
import logging
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .domain import add_message, goal_check, key, now

logger = logging.getLogger(__name__)


class RunConflict(Exception):
    pass


class State(TypedDict):
    project_id: str
    run_id: str
    text: str
    locale: str
    answer_to: dict | None
    status: str
    steps: int
    calls: int


class RunManager:
    def __init__(self, store, designer):
        self.store = store
        self.active = {}
        self.designer = designer
        graph = StateGraph(State)
        graph.add_node("design", self.design)
        graph.add_node("check", self.check)
        graph.add_edge(START, "design")
        graph.add_conditional_edges("design", lambda state: state["status"],
                                    {"running": "check", "awaiting_user": END, "stopped": END})
        graph.add_edge("check", END)
        self.graph = graph.compile()

    def emit(self, state, event_type, summary, **extra):
        self.store.append_event(state["project_id"], {
            "runId": state["run_id"], "type": event_type, "summary": summary,
            "at": now(), "tool": None, "ok": None, "durationMs": None, **extra,
        })

    async def design(self, state):
        result = await self.designer(self.store, state, self.emit)
        return {"status": result[0], "steps": result[1], "calls": result[-1]}

    async def check(self, state):
        project = self.store.get_project(state["project_id"])
        goal = goal_check(project)
        self.emit(state, "goal_check", "Goal met" if goal["met"] else "Open requirements",
                  ok=goal["met"], data=goal)
        return {"status": "done"}

    def start(self, project_id, text, locale, question_id=None, approve=None):
        if project_id in self.active:
            raise RunConflict("The designer is already working on this project")
        run_id = key("run")
        state = {"project_id": project_id, "run_id": run_id, "text": text, "locale": locale,
                 "status": "running", "answer_to": None, "steps": 0, "calls": 0}

        def begin(project):
            pending = project["pending"]
            if question_id is not None:
                if not pending or pending["id"] != question_id:
                    raise RunConflict("That question is no longer open")
                state["answer_to"] = pending
                if pending["kind"] == "approval" and pending["approvalKey"]:
                    granted = approve if approve is not None else text.casefold() in {
                        "approve", "yes", "ok", "允许", "同意", "批准",
                    }
                    project["approvals"].append({"key": pending["approvalKey"],
                                                 "granted": granted, "at": now()})
            project["pending"] = None
            add_message(project, "user", text, run_id)
            project["runs"].append({
                "id": run_id, "status": "running", "trigger": text[:200], "startedAt": now(),
                "endedAt": None, "iterations": 0, "toolCalls": 0, "renders": 0,
                "error": None, "goalCheck": None,
            })
            project["runs"] = project["runs"][-50:]

        self.store.mutate_project(project_id, begin)
        task = asyncio.create_task(self.run(state))
        self.active[project_id] = task
        task.add_done_callback(lambda _: self.active.pop(project_id, None))
        return run_id

    async def run(self, state):
        status, error, steps, calls = "failed", None, 0, 0
        try:
            self.emit(state, "run_started", state["text"][:200])
            result = await self.graph.ainvoke(state)
            status, steps, calls = result["status"], result["steps"], result["calls"]
        except asyncio.CancelledError:
            status = "stopped"
        except Exception:
            logger.exception("Design run failed")
            error = "设计运行失败" if state["locale"] == "zh-CN" else "Design run failed"
            self.emit(state, "error", error, ok=False)
        finally:
            def finish(project):
                run = next(run for run in project["runs"] if run["id"] == state["run_id"])
                run.update(status=status, endedAt=now(), iterations=steps, toolCalls=calls, error=error,
                           renders=sum(render.get("runId") == state["run_id"] for render in project["renders"]),
                           goalCheck=goal_check(project))
                if error:
                    add_message(project, "assistant", error, state["run_id"])

            self.store.mutate_project(state["project_id"], finish)
            self.emit(state, "run_finished", status, ok=status != "failed")

    def reconcile(self):
        for path in (self.store.root / "projects").glob("*.json"):
            project = self.store.get_project(path.stem)
            if not project or not any(run["status"] == "running" for run in project["runs"]):
                continue

            def fail(p):
                for run in p["runs"]:
                    if run["status"] == "running":
                        run.update(status="failed", endedAt=now(), error="Server restarted during run")

            self.store.mutate_project(path.stem, fail)

    async def shutdown(self):
        running = list(self.active.values())
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)

    def stop(self, project_id):
        task = self.active.get(project_id)
        if task:
            asyncio.get_running_loop().call_soon(task.cancel)
