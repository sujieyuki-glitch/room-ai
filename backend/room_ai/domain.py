from datetime import datetime, timezone
from uuid import uuid4

DEPENDENCIES = {
    "room": (),
    "brief": (),
    "directions": ("room", "brief"),
    "inspiration": ("directions",),
    "shopping": ("directions", "room", "brief"),
    "render": ("shopping", "directions"),
    "tasks": ("shopping",),
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def key(prefix):
    return f"{prefix}_{uuid4().hex}"


def create_project(owner_id, name):
    timestamp = now()
    return {
        "id": key("prj"),
        "ownerId": owner_id,
        "name": name,
        "currency": "CNY",
        "createdAt": timestamp,
        "updatedAt": timestamp,
        "photos": [],
        "room": None,
        "brief": None,
        "directions": [],
        "selectedDirectionId": None,
        "catalog": [],
        "shoppingList": None,
        "renders": [],
        "chosenRenderId": None,
        "tasks": [],
        "messages": [],
        "pending": None,
        "autopilot": False,
        "approvals": [],
        "decisions": [],
        "versions": dict.fromkeys(DEPENDENCIES, 0),
        "basedOn": {},
        "runs": [],
    }


def bump(project, artifact):
    versions = project["versions"]
    versions[artifact] = versions.get(artifact, 0) + 1
    project["basedOn"][artifact] = {
        source: versions.get(source, 0) for source in DEPENDENCIES[artifact]
    }


def latest_render(project, kind):
    return next(
        (render for render in reversed(project["renders"]) if render.get("kind", "shoppable") == kind),
        None,
    )


def selected_direction(project):
    return next(
        (item for item in project["directions"] if item["id"] == project["selectedDirectionId"]),
        None,
    )


def is_stale(project, artifact):
    field = {"shopping": "shoppingList"}.get(artifact, artifact)
    if artifact in ("inspiration", "render"):
        kind = "inspiration" if artifact == "inspiration" else "shoppable"
        exists = latest_render(project, kind) is not None
    else:
        exists = bool(project[field])
    if not exists:
        return False
    versions = project["versions"]
    sources = project["basedOn"].get(artifact, {})
    return any(
        versions.get(source, 0) != sources.get(source, 0) or is_stale(project, source)
        for source in DEPENDENCIES[artifact]
    )


def add_message(project, role, text, run_id=None):
    message = {"id": key("msg"), "role": role, "text": text, "runId": run_id, "createdAt": now()}
    project["messages"].append(message)
    return message


def goal_check(project):
    checks = []

    def add(name, ok, detail, optional=False):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "optional": optional})

    room = project["room"]
    unanswered = [item for item in (room or {}).get("questions", []) if not item.get("answer")]
    add("Room analyzed", room, room["summary"][:80] if room else "No room analysis yet")
    add("Room details confirmed", room and (room["confirmed"] or not unanswered),
        f"{len(unanswered)} open question(s)" if unanswered else "Confirmed")
    brief = project["brief"]
    budget = (brief or {}).get("budget")
    currency = project.get("currency", "CNY")
    unconfirmed = project.get("budgetNeedsConfirmation", False)
    budget_label = ("Confirm RMB budget" if unconfirmed else
                    f"¥{budget:g}" if budget is not None else "no budget limit")
    add("Brief", brief and not unconfirmed, f"{brief['intensity']} · {budget_label}" if brief else "No brief yet")
    direction = selected_direction(project)
    add("Design direction chosen", direction, direction["name"] if direction else "None selected")

    inspiration = latest_render(project, "inspiration")
    current = inspiration and not is_stale(project, "inspiration")
    add("Inspiration render", current, "Up to date" if current else
        "Out of date with the direction" if inspiration else "No concept render yet")
    critique = (inspiration or {}).get("critique")
    review_detail = "Not reviewed yet" if inspiration else "No render"
    if critique:
        review_detail = "Passed" if critique["pass"] else "; ".join(critique["issues"][:2])
    add("Design passed review", critique and critique["pass"], review_detail)

    shopping = project["shoppingList"]
    if shopping:
        stale = is_stale(project, "shopping")
        add("Shopping list", not stale, "Out of date" if stale else f"{len(shopping['lines'])} items")
        if budget is not None and shopping.get("currency", currency) == currency:
            add("Within budget", shopping["total"] <= budget, f"{shopping['total']:.2f} / {budget:g} {currency}")
    else:
        add("Shopping list", False, "None yet")

    shoppable = latest_render(project, "shoppable")
    critique = (shoppable or {}).get("critique")
    stale = is_stale(project, "render")
    detail = "Optional — the room with the real products"
    if shoppable:
        detail = "Out of date" if stale else "Not reviewed"
        if not stale and critique:
            detail = "Passed" if critique["pass"] else "Needs work"
    add("Shoppable render", shoppable and not stale and critique and critique["pass"], detail, True)

    tasks = project["tasks"]
    stale = is_stale(project, "tasks")
    add("Implementation checklist", tasks and not stale,
        "Out of date" if stale else f"{len(tasks)} tasks" if tasks else "None yet")
    gaps = [f"{check['name']}: {check['detail']}" for check in checks
            if not check["ok"] and not check["optional"]]
    return {"met": not gaps, "gaps": gaps, "checks": checks}


def project_view(project, running=False):
    return {
        **{field: value for field, value in project.items() if field not in {"catalog", "marketArchive"}},
        "currency": "CNY",
        "catalogCount": len(project["catalog"]),
        "renders": [{field: value for field, value in render.items() if field != "prompt"}
                    for render in project["renders"]],
        "running": running,
        "stale": [artifact for artifact in DEPENDENCIES if is_stale(project, artifact)],
        "goal": goal_check(project),
    }


def needs_mainland_migration(project):
    dims = (project.get("room") or {}).get("dimensions") or {}
    shopping = project.get("shoppingList") or {}
    return (project.get("currency") != "CNY" or shopping.get("currency") == "CAD"
            or "widthFt" in dims or "lengthFt" in dims)


def migrate_to_mainland(project):
    dims = (project.get("room") or {}).get("dimensions") or {}
    for old, new in (("widthFt", "widthCm"), ("lengthFt", "lengthCm")):
        if old in dims:
            feet = dims.pop(old)
            dims.setdefault(new, round(feet * 30.48, 2) if feet is not None else None)

    old_market = project.get("currency") != "CNY"
    old_list = (project["shoppingList"] or {}).get("currency") == "CAD"
    if not old_market and not old_list:
        return
    brief = project["brief"]
    archive = project.setdefault("marketArchive", [])
    old_renders = [render for render in project["renders"] if render.get("kind", "shoppable") == "shoppable"]
    archive.append({
        "currency": "CAD",
        "budget": (brief or {}).get("budget") if old_market else (project["shoppingList"] or {}).get("budget"),
        "shoppingList": project["shoppingList"], "catalog": project["catalog"] if old_market else [],
        "tasks": project["tasks"], "renders": old_renders,
        "directionEstimates": {entry["id"]: entry.get("estimatedCost") for entry in project["directions"]
                               if old_market or entry.get("currency") == "CAD"},
    })
    if old_market and brief and brief.get("budget") is not None:
        brief["budget"] = None
        project["budgetNeedsConfirmation"] = True
    for direction in project["directions"]:
        if old_market or direction.get("currency") == "CAD":
            direction["estimatedCost"] = 0
            direction["currency"] = "CNY"
    project.update(currency="CNY", shoppingList=None, tasks=[])
    if old_market:
        project["catalog"] = []
    archived_ids = {render["id"] for render in old_renders}
    project["renders"] = [render for render in project["renders"] if render["id"] not in archived_ids]
    if project["chosenRenderId"] in archived_ids:
        project["chosenRenderId"] = None
    if old_market:
        bump(project, "brief")
