import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

from .domain import now

SAFE_KEY = re.compile(r"[a-zA-Z0-9_-]+")
SAFE_FILE = re.compile(r"[a-zA-Z0-9_-]+\.[a-zA-Z0-9]+")


def checked(value, pattern=SAFE_KEY):
    if not pattern.fullmatch(value):
        raise ValueError("Invalid storage key")
    return value


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(data)
    try:
        os.replace(temporary.name, path)
    finally:
        Path(temporary.name).unlink(missing_ok=True)


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def encode(data):
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


class LocalStore:
    def __init__(self, root):
        self.root = Path(root)
        self.lock = RLock()

    def project_path(self, project_id):
        return self.root / "projects" / f"{checked(project_id)}.json"

    def get_project(self, project_id):
        return read_json(self.project_path(project_id))

    def list_projects(self, owner_id):
        projects = (read_json(path) for path in (self.root / "projects").glob("*.json"))
        return sorted(
            (project for project in projects if project and project["ownerId"] == owner_id),
            key=lambda project: project["updatedAt"],
            reverse=True,
        )

    def save_project(self, project):
        with self.lock:
            write(self.project_path(project["id"]), encode(project))

    def mutate_project(self, project_id, mutate):
        with self.lock:
            project = self.get_project(project_id)
            if project is None:
                raise KeyError(project_id)
            result = mutate(project)
            project["updatedAt"] = now()
            self.save_project(project)
            return project, result

    def event_path(self, project_id):
        return self.root / "events" / f"{checked(project_id)}.jsonl"

    def list_events(self, project_id, after=0):
        with self.lock:
            try:
                lines = self.event_path(project_id).read_text(encoding="utf-8").splitlines()
            except FileNotFoundError:
                return []
        return [event for event in map(json.loads, lines) if event["seq"] > after]

    def append_event(self, project_id, event):
        with self.lock:
            path = self.event_path(project_id)
            events = self.list_events(project_id)
            record = {**event, "seq": events[-1]["seq"] + 1 if events else 1}
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as stream:
                stream.write(encode(record) + b"\n")
            return record

    def get_preferences(self, owner_id):
        return read_json(self.root / "preferences" / f"{checked(owner_id)}.json",
                         {"likes": [], "dislikes": [], "notes": []})

    def save_preferences(self, owner_id, preferences):
        with self.lock:
            write(self.root / "preferences" / f"{checked(owner_id)}.json", encode(preferences))

    def file_path(self, project_id, filename):
        return self.root / "files" / checked(project_id) / checked(filename, SAFE_FILE)

    def put_file(self, project_id, filename, data):
        write(self.file_path(project_id, filename), data)
        return f"{project_id}/{filename}"
