PHASES = ("prep", "purchase", "setup", "style")

TASK_OUTPUT = {
    "type": "object",
    "required": ["tasks"],
    "properties": {"tasks": {
        "type": "array", "minItems": 1, "maxItems": 40,
        "items": {
            "type": "object",
            "required": ["key", "title", "detail", "phase", "dependsOn", "productId", "minutes"],
            "properties": {
                "key": {"type": "string", "minLength": 1, "maxLength": 80},
                "title": {"type": "string", "minLength": 1, "maxLength": 120},
                "detail": {"type": "string"},
                "phase": {"enum": PHASES},
                "dependsOn": {"type": "array", "items": {"type": "string"}},
                "productId": {"type": ["string", "null"]},
                "minutes": {"type": ["integer", "null"], "minimum": 1},
            },
        },
    }},
}


def normalize_task_plan(drafts, lines, previous, zh):
    products = {line["productId"]: line for line in lines}
    tasks = {}
    purchases = set()
    for draft in drafts:
        task = dict(draft)
        item = task["productId"]
        if task["key"] in tasks:
            continue
        if item not in products:
            if task["phase"] == "purchase":
                continue
            task["productId"] = None
        if task["phase"] == "purchase":
            if item in purchases:
                continue
            purchases.add(item)
        tasks[task["key"]] = task

    for item, line in products.items():
        if item in purchases:
            continue
        key = f"buy-{item}"
        while key in tasks:
            key += "-product"
        title = line["product"]["name"]
        amount = f" ×{line['qty']}" if line["qty"] > 1 else ""
        tasks[key] = {"key": key, "title": ("购买 " if zh else "Buy ") + title + amount,
                      "detail": line["placement"], "phase": "purchase", "dependsOn": [],
                      "productId": item, "minutes": 5}

    valid = set(tasks)
    remaining = dict(tasks)
    ordered = []
    old = {task["id"]: task for task in previous}
    old_by_title = {task["title"]: task for task in previous}
    while remaining:
        ready = [
            task for task in remaining.values()
            if not any(dependency in remaining and dependency != task["key"] for dependency in task["dependsOn"])
        ]
        task = min(ready or remaining.values(), key=lambda value: PHASES.index(value["phase"]))
        key = task["key"]
        del remaining[key]
        identifier = f"task-{key}"
        prior = old.get(identifier, old_by_title.get(task["title"], {}))
        dependencies = [f"task-{value}" for value in dict.fromkeys(task["dependsOn"])
                        if value in valid and value != key and value not in remaining]
        ordered.append({
            "id": identifier, "title": task["title"], "detail": task["detail"], "order": len(ordered),
            "phase": task["phase"], "dependsOn": dependencies, "productId": task["productId"],
            "minutes": task["minutes"], "done": prior.get("done", False), "doneAt": prior.get("doneAt"),
        })
    return ordered
