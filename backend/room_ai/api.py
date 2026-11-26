import asyncio
import hashlib
import hmac
import io
import os
import re
import secrets
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .domain import bump, create_project, key, now, project_view, migrate_to_mainland, needs_mainland_migration
from .store import LocalStore, encode
from .mock_agent import design_mock
from .agent import design_real
from .runs import RunConflict, RunManager

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
RoomType = Literal["bedroom", "living_room", "dining", "living_dining", "bathroom", "other"]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Create(Payload):
    name: Name = "My room"


class Brief(Payload):
    style: list[str]
    description: str
    colors: list[str]
    avoid: list[str]
    budget: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None
    roomType: RoomType | None = "bedroom"
    functions: list[str] = Field(default_factory=list)
    intensity: Literal["refresh", "restyle", "redesign"] = "refresh"
    rental: bool
    keep: list[str]
    mustHave: list[str]


class RoomAnswer(Payload):
    questionId: str
    answer: Annotated[str, Field(max_length=300)]


class RoomPatch(Payload):
    confirmed: bool = Field(default_factory=bool)
    bedSize: Literal["twin", "full", "queen", "king", "unknown"] = "unknown"
    answers: list[RoomAnswer] = Field(default_factory=list)


class ProjectPatch(Payload):
    name: Name = "My room"
    brief: Brief = Field(default_factory=lambda: Brief(
        style=[], description="", colors=[], avoid=[], budget=None, rental=False, keep=[], mustHave=[]
    ))
    chosenRenderId: str | None = None
    autopilot: bool = False
    room: RoomPatch = Field(default_factory=RoomPatch)


class TaskPatch(Payload):
    done: bool


class Message(Payload):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Answer(Payload):
    questionId: str
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    approve: bool | None = None


def normalize(data, filename):
    try:
        with Image.open(io.BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((1536, 1536))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=85)
            return buffer.getvalue(), image.width, image.height
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise HTTPException(415, f"Couldn't read {filename} as an image. Use JPEG, PNG or WebP.") from exc


def summary(project):
    currency = "CNY"
    shopping = project["shoppingList"] or {}
    renders, photos, tasks = project["renders"], project["photos"], project["tasks"]
    cover = next((render for render in renders if render["id"] == project["chosenRenderId"]), None)
    cover = cover or (renders[-1] if renders else photos[0] if photos else {})
    phase = ("Plan ready" if tasks else "Designing" if renders else
             "Room analyzed" if project["room"] else "Photos uploaded" if photos else "New")
    return {
        "id": project["id"], "name": project["name"], "updatedAt": project["updatedAt"],
        "cover": cover.get("path"), "budget": (project["brief"] or {}).get("budget"),
        "total": shopping.get("total") if shopping.get("currency", currency) == currency else None,
        "currency": currency,
        "tasks": {"done": sum(task["done"] for task in tasks), "total": len(tasks)}, "phase": phase,
    }


def create_app(store: LocalStore, secret: str, designer=design_mock):
    runs = RunManager(store, designer)

    @asynccontextmanager
    async def lifespan(app):
        runs.reconcile()
        try:
            yield
        finally:
            await runs.shutdown()

    app = FastAPI(title="Room AI", lifespan=lifespan)

    def prepare(project):
        if needs_mainland_migration(project):
            project, _ = store.mutate_project(project["id"], migrate_to_mainland)
        return project

    def sign(owner):
        return hmac.new(secret.encode(), owner.encode(), hashlib.sha256).hexdigest()

    @app.middleware("http")
    async def session(request: Request, call_next):
        raw = request.cookies.get("room_ai_owner", "")
        owner, _, signature = raw.partition(".")
        valid = bool(re.fullmatch(r"[0-9a-f]{32}", owner)) and hmac.compare_digest(sign(owner).encode(), signature.encode())
        request.state.owner = owner if valid else secrets.token_hex(16)
        response = await call_next(request)
        if not valid:
            owner = request.state.owner
            response.set_cookie("room_ai_owner", f"{owner}.{sign(owner)}", httponly=True,
                                samesite="lax", max_age=60 * 60 * 24 * 365)
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        return JSONResponse({"error": error.detail}, status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        issues = [".".join(map(str, issue["loc"])) + ": " + issue["msg"] for issue in error.errors()]
        return JSONResponse({"error": "; ".join(issues)}, status_code=400)

    def owned(request, project_id):
        try:
            project = store.get_project(project_id)
        except ValueError:
            project = None
        if project is None or project["ownerId"] != request.state.owner:
            raise HTTPException(404, "This project doesn't exist or isn't yours.")
        return prepare(project)

    @app.get("/api/projects")
    def list_projects(request: Request):
        return [summary(prepare(project)) for project in store.list_projects(request.state.owner)]

    @app.post("/api/projects", status_code=201)
    def new_project(request: Request, body: Create = Create()):
        project = create_project(request.state.owner, body.name)
        store.save_project(project)
        return {"id": project["id"]}

    @app.get("/api/projects/{project_id}")
    def get_project(request: Request, project_id: str):
        return project_view(owned(request, project_id), project_id in runs.active)

    @app.patch("/api/projects/{project_id}")
    def patch_project(request: Request, project_id: str, body: ProjectPatch):
        owned(request, project_id)
        patch = body.model_dump(exclude_unset=True)
        if "brief" in patch:
            patch["brief"] = body.brief.model_dump()

        def apply(project):
            if "chosenRenderId" in patch:
                render = patch["chosenRenderId"]
                if render and not any(item["id"] == render for item in project["renders"]):
                    raise HTTPException(400, "Unknown render")
            for field in ("name", "autopilot", "chosenRenderId"):
                if field in patch:
                    project[field] = patch[field]
            changed_brief = "brief" in patch and patch["brief"] != project["brief"]
            if changed_brief:
                project["brief"] = patch["brief"]
            if "brief" in patch:
                confirmed_now = project.pop("budgetNeedsConfirmation", False)
                if changed_brief or confirmed_now:
                    bump(project, "brief")
            room = project["room"]
            if "room" in patch and room:
                changes = patch["room"]
                if "confirmed" in changes:
                    room["confirmed"] = changes["confirmed"]
                if "bedSize" in changes and changes["bedSize"] != room.get("bedSize"):
                    room["bedSize"] = changes["bedSize"]
                    bump(project, "room")
                answers = {answer["questionId"]: answer["answer"] for answer in changes.get("answers", [])}
                for question in room["questions"]:
                    if question["id"] in answers:
                        question["answer"] = answers[question["id"]]

        project, _ = store.mutate_project(project_id, apply)
        return project_view(project, project_id in runs.active)

    @app.delete("/api/projects/{project_id}", status_code=204)
    def delete_project(request: Request, project_id: str):
        with store.lock:
            owned(request, project_id)
            if project_id in runs.active:
                raise HTTPException(409, "Stop the designer before deleting")
            store.project_path(project_id).unlink()
            store.event_path(project_id).unlink(missing_ok=True)
            files = store.root / "files" / project_id
            if files.is_dir():
                shutil.rmtree(files)
        return Response(status_code=204)

    @app.post("/api/projects/{project_id}/photos", status_code=201)
    def upload_photos(request: Request, project_id: str,
                      photos: Annotated[list[UploadFile], File()] = (),
                      kind: Annotated[str, Form()] = "room"):
        owned(request, project_id)
        if not photos:
            raise HTTPException(400, "No photos in upload")
        kind = "progress" if kind == "progress" else "room"
        maximum = 25 * 1024 * 1024
        normalized = []
        for upload in photos:
            data = upload.file.read(maximum + 1)
            if len(data) > maximum:
                raise HTTPException(413, f"{upload.filename} is over 25 MB")
            normalized.append(normalize(data, upload.filename))

        saved = []

        def apply(project):
            count = sum(photo["kind"] == "room" for photo in project["photos"])
            if kind == "room" and count + len(normalized) > 5:
                raise HTTPException(400, "Up to 5 room photos")
            for data, width, height in normalized:
                photo_id = key("ph")
                filename = f"{photo_id}.jpg"
                path = store.put_file(project_id, filename, data)
                saved.append(filename)
                project["photos"].append({
                    "id": photo_id, "path": path, "width": width, "height": height,
                    "kind": kind, "emptyPath": None, "createdAt": now(),
                })

        with store.lock:
            owned(request, project_id)
            try:
                project, _ = store.mutate_project(project_id, apply)
            except Exception:
                for filename in saved:
                    store.file_path(project_id, filename).unlink(missing_ok=True)
                raise
        return project_view(project, project_id in runs.active)

    @app.delete("/api/projects/{project_id}/photos/{photo_id}")
    def delete_photo(request: Request, project_id: str, photo_id: str):
        owned(request, project_id)

        def apply(project):
            if any(render["photoId"] == photo_id for render in project["renders"]):
                raise HTTPException(409, "This photo has renders based on it")
            project["photos"] = [photo for photo in project["photos"] if photo["id"] != photo_id]

        project, _ = store.mutate_project(project_id, apply)
        return project_view(project, project_id in runs.active)

    @app.get("/api/files/{project_id}/{filename}")
    def get_file(request: Request, project_id: str, filename: str):
        owned(request, project_id)
        try:
            path = store.file_path(project_id, filename)
        except ValueError:
            raise HTTPException(404, "File not found") from None
        if not path.is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})

    @app.patch("/api/projects/{project_id}/tasks/{task_id}")
    def patch_task(request: Request, project_id: str, task_id: str, body: TaskPatch):
        owned(request, project_id)

        def apply(project):
            task = next((task for task in project["tasks"] if task["id"] == task_id), None)
            if task is None:
                raise HTTPException(404, "Task not found")
            task.update(done=body.done, doneAt=now() if body.done else None)

        project, _ = store.mutate_project(project_id, apply)
        return project_view(project, project_id in runs.active)

    def locale(request):
        requested = request.headers.get("x-room-ai-locale", request.headers.get("accept-language", "en"))
        return "zh-CN" if requested.lower().startswith("zh") else "en"


    @app.post("/api/projects/{project_id}/messages", status_code=202)
    async def send_message(request: Request, project_id: str, body: Message):
        project = owned(request, project_id)
        if project.get("budgetNeedsConfirmation"):
            raise HTTPException(409, "Confirm the RMB budget in the design brief first")
        try:
            return {"runId": runs.start(project_id, body.text, locale(request))}
        except RunConflict as exc:
            raise HTTPException(409, str(exc)) from exc


    @app.post("/api/projects/{project_id}/answer", status_code=202)
    async def answer(request: Request, project_id: str, body: Answer):
        project = owned(request, project_id)
        if project.get("budgetNeedsConfirmation"):
            raise HTTPException(409, "Confirm the RMB budget in the design brief first")
        try:
            return {"runId": runs.start(project_id, body.answer, locale(request), body.questionId, body.approve)}
        except RunConflict as exc:
            raise HTTPException(409, str(exc)) from exc


    @app.post("/api/projects/{project_id}/stop", status_code=204)
    async def stop(request: Request, project_id: str):
        owned(request, project_id)
        runs.stop(project_id)
        return Response(status_code=204)


    @app.get("/api/projects/{project_id}/events")
    async def events(request: Request, project_id: str, after: int = 0):
        owned(request, project_id)
        last = request.headers.get("last-event-id", "")
        cursor = max(after, int(last)) if last.isascii() and last.isdecimal() and len(last) < 19 else after

        async def stream() -> AsyncIterator[bytes]:
            nonlocal cursor
            ticks = 0
            yield b": connected\n\n"
            while not await request.is_disconnected():
                records = await asyncio.to_thread(store.list_events, project_id, cursor)
                for record in records:
                    cursor = record["seq"]
                    yield f"id: {cursor}\ndata: ".encode() + encode(record) + b"\n\n"
                if ticks == 60:
                    yield b": heartbeat\n\n"
                    ticks = 0
                ticks += 1
                await asyncio.sleep(0.25)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def persistent_secret(root):
    configured = os.getenv("ROOM_AI_SESSION_SECRET")
    if configured:
        return configured
    root.mkdir(parents=True, exist_ok=True)
    path = root / "session-secret"
    try:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text(encoding="utf-8")


def app_factory():
    config_file = Path(__file__).resolve().parents[2] / ".env.local"
    load_dotenv(config_file, override=False, interpolate=False, encoding="utf-8-sig")
    root = Path(os.getenv("ROOM_AI_DATA_DIR", ".data"))
    mode = os.getenv("ROOM_AI_MODE", "mock")
    if mode not in {"mock", "live"}:
        raise RuntimeError("ROOM_AI_MODE must be mock or live")
    if mode == "live" and not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("Set OPENAI_API_KEY in the room-ai .env.local file before starting live mode")
    app = create_app(LocalStore(root), persistent_secret(root), design_real if mode == "live" else design_mock)
    frontend_port = os.getenv("ROOM_AI_ORIGINAL_FRONTEND_PORT")
    if frontend_port:
        from .original_frontend import gateway
        return gateway(app, int(frontend_port))
    return app
