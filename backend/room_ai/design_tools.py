import asyncio
import hashlib
import json
import mimetypes
import logging
import re
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator

from .domain import add_message, bump, goal_check, is_stale, key, now, selected_direction
from .services import ikea_url, image_url
from .knowledge import evidence_for, retrieve

logger = logging.getLogger(__name__)
from .shopping import validate
from .tasks import TASK_OUTPUT, normalize_task_plan

CONTRACTS = json.loads(Path(__file__).with_name("contracts.json").read_text(encoding="utf-8-sig"))
TOOLS = {tool["name"]: tool for tool in CONTRACTS["tools"]}
OBJECT = {"type": "object"}
SCORE = {"type": "number", "minimum": 0, "maximum": 10}
CRITIQUE = {
    **OBJECT,
    "properties": {
        **dict.fromkeys(("structure", "designQuality", "productFidelity", "briefFit"), SCORE),
        "issues": {"type": "array", "items": {"type": "string"}}, "fixInstructions": {"type": "string"},
    },
    "required": ["structure", "designQuality", "productFidelity", "briefFit", "issues", "fixInstructions"],
}


class ToolRejected(Exception):
    def __init__(self, message, approval=None, data=None):
        super().__init__(message)
        self.approval = approval
        self.data = data


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class DesignTools:
    def __init__(self, store, state, services):
        self.store, self.state, self.services = store, state, services

    @property
    def project(self):
        return self.store.get_project(self.state["project_id"])

    @property
    def run_id(self):
        return self.state["run_id"]

    @property
    def zh(self):
        return self.state["locale"] == "zh-CN"

    def mutate(self, fn):
        return self.store.mutate_project(self.state["project_id"], fn)[1]

    def reply(self, text):
        self.mutate(lambda project: add_message(project, "assistant", text, self.run_id))

    def artifact(self, field, kind, value):
        def apply(project):
            project[field] = value
            bump(project, kind)
        self.mutate(apply)

    def local_image(self, path):
        owner, file = path.split("/", 1)
        if owner != self.state["project_id"]:
            raise ToolRejected("Image is outside this project")
        return file, self.store.file_path(owner, file).read_bytes(), mimetypes.guess_type(file)[0] or "image/jpeg"

    async def structured(self, label, schema, prompt, images=(), fast=False):
        result = await self.services.structured(label, schema, prompt, self.state["locale"], images, fast)
        errors = list(Draft202012Validator(schema).iter_errors(result))
        if errors:
            raise ToolRejected(f"{label} returned invalid data: {errors[0].message}")
        return result

    def approved(self, approval, explanation):
        previous = next((item for item in reversed(self.project["approvals"]) if item["key"] == approval), None)
        if previous and previous["granted"]:
            return
        if previous:
            raise ToolRejected("The user declined this action")
        raise ToolRejected(explanation, approval)

    async def execute(self, name, args):
        if name not in TOOLS:
            raise ToolRejected("Unknown tool")
        errors = list(Draft202012Validator(TOOLS[name]["parameters"]).iter_errors(args))
        if errors:
            raise ToolRejected(errors[0].message)
        return await getattr(self, name)(args)

    async def get_preferences(self, args):
        project = self.project
        return {"preferences": self.store.get_preferences(project["ownerId"]), "brief": project["brief"]}

    async def analyze_room(self, args):
        photos = [photo for photo in self.project["photos"] if photo["kind"] == "room"]
        if not photos:
            raise ToolRejected("Upload room photographs first")
        images = [image_url(data, mime) for _, data, mime in (self.local_image(photo["path"]) for photo in photos)]
        room = await self.structured("room", CONTRACTS["room"],
            "Identify architecture, movable furniture, lamps, colors, rental constraints and opportunities. "
            "Estimate dimensions in centimeters, mark uncertain details as questions, and never mark the room confirmed "
            "when unresolved questions materially affect the design. Focus: " + args.get("focus", ""), images)
        room.setdefault("roomType", "bedroom")
        room.setdefault("functions", [])
        room.setdefault("personalItems", [])
        for question in room["questions"]:
            question.setdefault("options", [])
            question.setdefault("answer", None)
        brief = self.project["brief"] or {}
        intended = brief.get("roomType")
        if intended and intended != room["roomType"]:
            room["confirmed"] = False
            if not any(question["id"] == "purpose" for question in room["questions"]):
                question = ("照片中的空间与需求类型不同。这次改造希望实现什么用途？" if self.zh else
                            "The room looks different from the brief. What should it be used for after the makeover?")
                room["questions"].append({"id": "purpose", "question": question, "options": [], "answer": None})
        self.artifact("room", "room", room)
        return room

    def quoted(self, args):
        quote = (args.get("userQuote") or "").strip()
        text = self.state["text"]
        return quote if len(quote) >= 3 and quote.casefold() in text.casefold() else ""

    async def update_project(self, args):
        current = self.project
        changes = args.get("brief", {})
        old = current["brief"]
        relaxed = []
        if old:
            budget = changes.get("budget", old["budget"])
            if old["budget"] is not None and (budget is None or budget > old["budget"]):
                relaxed.append("budget")
            if old["rental"] and changes.get("rental") is False:
                relaxed.append("rental")
            if "intensity" in changes and ["refresh", "restyle", "redesign"].index(changes["intensity"]) > ["refresh", "restyle", "redesign"].index(old["intensity"]):
                relaxed.append("intensity")
            for field in ("avoid", "keep", "mustHave"):
                if field in changes and set(old[field]) - set(changes[field]):
                    relaxed.append(field)
        quote = self.quoted(args)
        explicit_amount = (
            relaxed == ["budget"] and changes.get("budget") is not None and quote
            and re.search(r"budget|raise|increase|预算|提高|加到|调到", quote, re.I)
            and any(float(number) == changes["budget"] for number in re.findall(r"\d+(?:\.\d+)?", quote.replace(",", "")))
        )
        if relaxed and not explicit_amount:
            digest = hashlib.sha256(json_text({name: changes[name] for name in sorted(changes)}).encode()).hexdigest()[:16]
            self.approved(f"relax:{digest}", "Request approval before relaxing " + ", ".join(relaxed))
        if changes and not old and "budget" not in changes:
            raise ToolRejected("A new brief requires an explicit budget, or null if the user has no limit")

        def apply(project):
            if changes:
                base = project["brief"] or {
                    "roomType": None, "functions": [], "style": [], "description": "", "colors": [], "avoid": [],
                    "budget": None, "intensity": "refresh", "rental": True, "keep": [], "mustHave": [],
                }
                next_brief = {**base, **changes}
                if next_brief != project["brief"]:
                    project["brief"] = next_brief
                    bump(project, "brief")
            room = project["room"]
            patch = args.get("room", {})
            if room and patch:
                before = json_text({k: v for k, v in room.items() if k not in ("confirmed", "questions")})
                for field in ("bedSize", "lampSurfaces", "confirmed"):
                    if field in patch:
                        room[field] = patch[field]
                for field in ("widthCm", "lengthCm"):
                    if field in patch:
                        room["dimensions"].update({field: patch[field], "source": "user"})
                for item in patch.get("furnitureKeep", []):
                    match = next((f for f in room["furniture"] if item["name"].casefold() in f["name"].casefold()), None)
                    if match:
                        match["keep"] = item["keep"]
                answers = {a["questionId"]: a["answer"] for a in patch.get("answers", [])}
                for question in room["questions"]:
                    if question["id"] in answers:
                        question["answer"] = answers[question["id"]]
                if before != json_text({k: v for k, v in room.items() if k not in ("confirmed", "questions")}):
                    bump(project, "room")
            if args.get("decision"):
                project["decisions"] = (project["decisions"] + [{"at": now(), "text": args["decision"]}])[-60:]

        self.mutate(apply)
        prefs = args.get("preferences")
        if prefs:
            with self.store.lock:
                preferences = self.store.get_preferences(current["ownerId"])
                for field, add_key in (("likes", "addLikes"), ("dislikes", "addDislikes"), ("notes", "addNotes")):
                    preferences[field] = list(dict.fromkeys(preferences[field] + prefs.get(add_key, [])))[-40:]
                self.store.save_preferences(current["ownerId"], preferences)
        return {"updated": True}

    async def generate_design_plan(self, args):
        project = self.project
        if not project["room"] or not project["brief"]:
            raise ToolRejected("Analyze the room and establish the brief first")
        count = args.get("count", 2)
        direction_schema = CONTRACTS["direction"]
        partial = {**direction_schema, "required": [name for name in direction_schema["required"] if name != "id"]}
        knowledge = []
        try:
            query = json_text({"room": project["room"]["summary"], "brief": project["brief"],
                               "revision": args.get("guidance")})[:5000]
            room_type = project["brief"]["roomType"] or project["room"]["roomType"]
            knowledge = await asyncio.wait_for(retrieve(self.services, query, room_type, self.state["locale"]), 12)
        except Exception:
            logger.warning("Design knowledge retrieval unavailable; continuing without references")
        if knowledge:
            partial["properties"] = {
                **partial["properties"],
                "evidenceIds": {"type": "array", "uniqueItems": True,
                                "items": {"enum": [entry["id"] for entry in knowledge]}},
            }
        schema = {**OBJECT, "required": ["directions"], "properties": {
            "directions": {"type": "array", "minItems": count, "maxItems": count, "items": partial},
        }}
        result = await self.structured("directions", schema,
            "Develop distinctive, practical directions. Include an image edit prompt, a clear focal point, "
            "and preserve rental constraints, keep-list and circulation. Give estimatedCost in the specified currency. If knowledge supports the design, list its IDs in evidenceIds.\n" + json_text({
                "room": project["room"], "brief": project["brief"], "currency": "CNY",
                "preferences": self.store.get_preferences(project["ownerId"]), "guidance": args.get("guidance"), "knowledge": knowledge,
            }))
        directions = []
        for item in result["directions"]:
            evidence = evidence_for(item, knowledge)
            directions.append({**item, "id": key("dir"), "evidence": evidence,
                               "currency": "CNY"})
        def save(p):
            p["directions"] = (p["directions"] + directions)[-20:]
            bump(p, "directions")
        self.mutate(save)
        return directions

    async def select_direction(self, args):
        project = self.project
        target = next((item for item in project["directions"] if item["id"] == args["directionId"]), None)
        if not target:
            raise ToolRejected("Unknown design direction")
        previous = project["selectedDirectionId"]
        chosen = next((render for render in project["renders"] if render["id"] == project["chosenRenderId"]), None)
        if previous and previous != target["id"] and chosen and chosen["directionId"] == previous:
            pending = self.state.get("answer_to")
            explicit = pending and pending["kind"] == "choice" and self.state["text"] == target["name"]
            quote = self.quoted(args)
            if not explicit and not (quote and (target["name"].casefold() in quote.casefold() or target["id"] in quote)):
                self.approved(f"direction:{target['id']}", "Request approval before replacing the chosen direction")
        if previous != target["id"]:
            self.artifact("selectedDirectionId", "directions", target["id"])
        return {"selected": target["id"]}

    async def search_products(self, args):
        results = await asyncio.gather(*(self.services.search(q["query"], q["category"]) for q in args["queries"]),
                                       return_exceptions=True)
        if all(isinstance(result, Exception) for result in results):
            raise results[0]
        found, failures = [], []
        for query, result in zip(args["queries"], results):
            if isinstance(result, Exception):
                failures.append(query["query"])
            else:
                found.extend(result)
        def save(project):
            catalog = {product["id"]: product for product in project["catalog"]}
            for product in found:
                product["fit"] = catalog.get(product["id"], {}).get("fit")
                catalog[product["id"]] = product
            project["catalog"] = list(catalog.values())[-480:]
        self.mutate(save)
        return {"products": [{field: product[field] for field in ("id", "name", "category", "type", "size", "price")}
                             for product in found[:60]], "failedQueries": failures}

    async def compare_products(self, args):
        project = self.project
        direction = selected_direction(project)
        candidates = [product for product in project["catalog"] if product["category"] in args["categories"]][-120:]
        if not direction or not candidates:
            raise ToolRejected("Select a direction and search for products first")
        score_schema = {**OBJECT, "required": ["id", "score", "reason"], "properties": {
            "id": {"type": "string"}, "score": SCORE, "reason": {"type": "string"},
        }}
        result = await self.structured("product_fit", {**OBJECT, "required": ["scores"], "properties": {
            "scores": {"type": "array", "items": score_schema},
        }}, json_text({"direction": direction, "products": candidates, "brief": project["brief"]}), fast=True)
        scores = {item["id"]: {"score": item["score"], "reason": item["reason"], "directionId": direction["id"]}
                  for item in result["scores"]}
        allowed = {item["id"] for item in candidates}
        def apply(p):
            for product in p["catalog"]:
                if product["id"] in scores and product["id"] in allowed:
                    product["fit"] = scores[product["id"]]
        self.mutate(apply)
        catalog = self.project["catalog"]
        top = args.get("top", 5)
        return {category: sorted(
            [p for p in catalog if p["category"] == category and p["fit"] and p["fit"]["directionId"] == direction["id"]],
            key=lambda p: (-p["fit"]["score"], p["price"]),
        )[:top] for category in args["categories"]}

    async def optimize_budget(self, args):
        project = self.project
        if not selected_direction(project) or not project["brief"] or is_stale(project, "directions"):
            raise ToolRejected("Select an up-to-date design and establish the brief first")
        result = validate(args["items"], project)
        if result["errors"]:
            raise ToolRejected("; ".join(result["errors"]), data={"alternatives": result["alternatives"]})
        self.artifact("shoppingList", "shopping", {
            **{field: result[field] for field in ("lines", "total", "breakdown", "warnings")},
            "directionId": project["selectedDirectionId"], "budget": project["brief"]["budget"],
            "currency": "CNY", "createdAt": now(),
        })
        return {"total": result["total"], "warnings": result["warnings"], "items": len(result["lines"])}

    async def render_concept(self, args):
        return await self.render(args, "inspiration")

    async def generate_room_image(self, args):
        return await self.render(args, "shoppable")

    async def render(self, args, kind):
        project = self.project
        direction = selected_direction(project)
        photo = next((p for p in project["photos"] if p["id"] == args.get("photoId")), None)
        photo = photo or next((p for p in project["photos"] if p["kind"] == "room"), None)
        if not direction or not photo:
            raise ToolRejected("Select a concept and upload a room photo first")
        if kind == "shoppable" and (not project["shoppingList"] or is_stale(project, "shopping")):
            raise ToolRejected("Build a current shopping list first")
        current = [r for r in project["renders"] if r.get("runId") == self.run_id]
        if sum(r["kind"] == kind for r in current) >= (2 if kind == "shoppable" else 3):
            raise ToolRejected(f"The {kind} rerender limit for this request was reached")
        if any(r["kind"] == kind and (r["critique"] or {}).get("pass") for r in current) and not args.get("revisionNote"):
            raise ToolRejected("A render of this kind has already passed in this run")
        if len(current) >= 3:
            self.approved(f"render:extra:{len(project['renders'])}", "Request approval for an additional image")
        original = self.local_image(photo["path"])
        size = "1536x1024" if photo["width"] > photo["height"] * 1.1 else "1024x1536" if photo["height"] > photo["width"] * 1.1 else "1024x1024"
        stage = (project["brief"] or {}).get("intensity") == "redesign" or direction.get("layoutChange")
        images = [original]
        if stage:
            keep = (project["brief"] or {}).get("keep", [])
            room_type = (project["brief"] or {}).get("roomType") or (project["room"] or {}).get("roomType")
            # A changed keep-list can invalidate an otherwise reusable staged image.
            stamp = hashlib.sha256(json_text([room_type, keep]).encode()).hexdigest()[:12]
            filename = f"{photo['id']}-empty-{stamp}.png"
            staged_file = self.store.file_path(project["id"], filename)
            if not staged_file.exists():
                image, _ = await self.services.edit([original],
                    "Remove moveable furniture and decor. Preserve room geometry, openings, surfaces, lighting, fixed "
                    "fixtures including bathroom plumbing, point of view and these keep items: " + json_text(keep), size)
                empty_path = self.store.put_file(project["id"], filename, image)
                def save_stage(p):
                    target = next((item for item in p["photos"] if item["id"] == photo["id"]), None)
                    if target:
                        target["emptyPath"] = empty_path
                self.mutate(save_stage)
            images.insert(0, (filename, staged_file.read_bytes(), "image/png"))
        base_count = len(images)
        refs = []
        remote_references = False
        if kind == "shoppable":
            lines = sorted(project["shoppingList"]["lines"], key=lambda line: {"high": 0, "medium": 1, "low": 2}[line["impact"]])[:14]
            downloaded = await asyncio.gather(*(self.services.product_image(line["product"]["image"], i)
                                                for i, line in enumerate(lines)))
            refs = [line for line, image in zip(lines, downloaded) if image is not None]
            if refs:
                images.extend(image for image in downloaded if image is not None)
            else:
                refs = [line for line in lines if ikea_url(line["product"]["image"])]
                if not refs:
                    raise ToolRejected("The shopping list contains no usable official IKEA image links")
                images.extend(line["product"]["image"] for line in refs)
                remote_references = True
        instruction = (
            "Furnish image 1, the staged room, using image 2 as the original architecture reference."
            if stage else "Edit the client's original room in image 1."
        )
        instruction += " Preserve architecture, views, circulation, fixed features and the keep-list."
        if kind == "shoppable":
            instruction += " Match the reference products exactly. Do not invent unlisted featured products."
        prompt = instruction + "\n" + json_text({
            "room": project["room"], "brief": project["brief"], "direction": direction,
            "references": [{"image": index + base_count + 1, "name": line["product"]["name"], "placement": line["placement"]}
                           for index, line in enumerate(refs)],
            "revision": args.get("revisionNote"), "fixes": args.get("fixInstructions"),
        })
        try:
            data, model = await self.services.edit(images, prompt, size)
        except httpx.HTTPStatusError as exc:
            if not remote_references or exc.response.status_code not in (400, 403, 415, 422):
                raise
            raise ToolRejected(
                "宜家图片拒绝了本机下载，图像服务也未接受官方参考图链接。请保留灵感图，继续生成执行清单。"
                if self.zh else
                "IKEA images were unavailable locally and the image service did not accept their official URLs. "
                "Keep the inspiration render and continue with the implementation checklist."
            ) from exc
        render_id = key("rnd")
        path = self.store.put_file(project["id"], f"{render_id}.png", data)
        record = {"id": render_id, "kind": kind, "directionId": direction["id"], "photoId": photo["id"],
                  "path": path, "model": model, "prompt": prompt, "revisionNote": args.get("revisionNote"),
                  "productIds": [line["productId"] for line in refs], "critique": None,
                  "createdAt": now(), "runId": self.run_id}
        def apply(p):
            p["renders"].append(record)
            bump(p, "inspiration" if kind == "inspiration" else "render")
        self.mutate(apply)
        return {"renderId": render_id, "kind": kind}

    async def critique_render(self, args):
        project = self.project
        render = next((r for r in project["renders"] if r["id"] == args["renderId"]), None)
        photo = render and next((p for p in project["photos"] if p["id"] == render["photoId"]), None)
        if not photo:
            raise ToolRejected("Render or original photo not found")
        images = [image_url(data, mime) for _, data, mime in (self.local_image(item["path"]) for item in (photo, render))]
        catalog = {product["id"]: product for product in project["catalog"]}
        images.extend(catalog[pid]["image"] for pid in render["productIds"][:10] if pid in catalog)
        review = await self.structured("critique", CRITIQUE, "Image 1 is the original; image 2 is the result. "
            "Check preservation of the original room, design, safety, brief match and product references.\n"
            + json_text({"kind": render["kind"], "brief": project["brief"], "revision": render["revisionNote"]}), images)
        inspiration = render["kind"] == "inspiration"
        review["pass"] = (review["structure"] >= 7 and review["briefFit"] >= 7
                          and (review["designQuality"] >= 7 if inspiration else review["productFidelity"] >= 6))
        if inspiration:
            review["productFidelity"] = None
        def apply(p):
            next(item for item in p["renders"] if item["id"] == render["id"])["critique"] = review
        self.mutate(apply)
        return review

    async def create_tasks(self, args):
        project = self.project
        if not project["shoppingList"] or is_stale(project, "shopping"):
            raise ToolRejected("Build a current shopping list first")
        lines = project["shoppingList"]["lines"]
        result = await self.structured("makeover_tasks", TASK_OUTPUT,
            "Make an ordered checklist for this client's room that covers preparation, purchases, setup and styling. "
            "Include dimensions to verify, placement and rental-safe mounting where applicable. Each purchase must use "
            "the corresponding productId. Use short stable task keys and make dependencies refer to task keys.\n"
            + json_text({"room": project["room"], "brief": project["brief"], "lines": lines,
                         "notes": args.get("notes"), "previous": project["tasks"]}), fast=True)
        tasks = normalize_task_plan(result["tasks"], lines, project["tasks"], self.zh)
        self.artifact("tasks", "tasks", tasks)
        return {"tasks": len(tasks)}

    async def ask_user(self, args):
        if self.project["autopilot"]:
            raise ToolRejected("Autopilot is on: record an assumption and continue; skip actions requiring approval")
        kind, question = args["kind"], args["question"]
        approval = args.get("approvalKey")
        if kind == "approval" and approval not in self.state.get("approval_keys", []):
            raise ToolRejected("Use the approval key returned by a gated tool")
        options = args.get("options", [])
        if kind == "approval" and not options:
            options = ["批准", "暂不"] if self.zh else ["Approve", "Not now"]
        pending = {"id": key("ask"), "kind": kind, "question": question, "options": options,
                   "approvalKey": approval, "runId": self.run_id, "createdAt": now()}
        def apply(p):
            p["pending"] = pending
            add_message(p, "assistant", question, self.run_id)
        self.mutate(apply)
        return {"end": "awaiting_user", "question": question}

    async def finish(self, args):
        check = goal_check(self.project)
        if not check["met"] and (args["goalMet"] or not args.get("remainingGaps")):
            raise ToolRejected("Report or resolve the open requirements", data=check["gaps"])
        self.reply(args["summary"])
        return {"end": "running"}
