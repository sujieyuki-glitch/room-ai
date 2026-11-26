import asyncio
import os
from time import perf_counter
from io import BytesIO

from PIL import Image, ImageEnhance

from .domain import add_message, bump, is_stale, key, now, selected_direction
from .mock_catalog import SPACES, candidates
from .shopping import validate


async def design_mock(store, state, emit):
    project_id, run_id = state["project_id"], state["run_id"]
    zh = state["locale"] == "zh-CN"
    project = store.get_project(project_id)
    currency = "CNY"
    steps = 0

    async def step(tool, label, change):
        nonlocal project, steps
        started = perf_counter()
        emit(state, "tool_call", label, tool=tool)
        await asyncio.sleep(max(0, float(os.getenv("ROOM_AI_MOCK_STEP_SECONDS", "0.04"))))
        project, _ = store.mutate_project(project_id, change)
        emit(state, "tool_result", label, tool=tool, ok=True, durationMs=round((perf_counter() - started) * 1000))
        steps += 1

    def say(text):
        store.mutate_project(project_id, lambda item: add_message(item, "assistant", text, run_id))

    async def ask(question, options, kind="choice"):
        def change(item):
            item["pending"] = {
                "id": key("ask"), "kind": kind, "question": question, "options": options,
                "approvalKey": None, "runId": run_id, "createdAt": now(),
            }
            add_message(item, "assistant", question, run_id)
        await step("ask_user", "已向用户提问" if zh else f"Asked user ({kind})", change)
        emit(state, "question", question)
        return "awaiting_user", steps

    photos = [photo for photo in project["photos"] if photo["kind"] == "room"]
    if not photos or not project["brief"]:
        say("请先上传房间照片并填写设计需求。" if zh else "Upload a room photo and complete the design brief first.")
        return "running", steps

    text = state["text"]
    lowered = text.casefold()
    assumptions = []
    if not project["room"] or "re-check" in lowered or "重新检查" in text:
        def analyze(item):
            brief = item["brief"]
            item["room"] = {
                "summary": "测试房间分析" if zh else "Mock room analysis",
                "confirmed": bool(brief["roomType"]) and brief["roomType"] != "bedroom",
                "roomType": brief["roomType"] or "bedroom", "functions": brief["functions"],
                "dimensions": {"widthCm": 259 if brief["roomType"] == "bedroom" else 335,
                               "lengthCm": 320 if brief["roomType"] == "bedroom" else 427, "source": "estimated"},
                "bedSize": "full" if brief["roomType"] == "bedroom" else "unknown", "furniture": [], "architecture": ["墙、门窗和地面" if zh else "Walls, windows and floor"], "personalItems": [],
                "colors": [], "lighting": {"natural": "日光" if zh else "Daylight", "artificial": "", "colorTemp": "neutral"},
                "lampSurfaces": 1, "constraints": [],
                "opportunities": ["保留通道并补充局部照明" if zh else "Keep pathways clear and add task lighting"],
                "questions": ([{"id": "heater", "question": (
                    "窗下是暖气还是普通窗台？" if zh else "Is the piece below the window a heater or a simple ledge?"
                ), "options": ["普通窗台", "暖气"] if zh else ["Just a ledge", "It is a heater"], "answer": None}]
                              if brief["roomType"] == "bedroom" else []), "confidence": 0.85,
            }
            bump(item, "room")
        await step("analyze_room", "分析房间" if zh else "Analyze room", analyze)

    if not project["brief"]["roomType"]:
        label_index = int(zh)
        options = [data[label_index] for code, data in SPACES.items() if code != "other"]
        selected = next((code for code, data in SPACES.items() if lowered in {name.casefold() for name in data[:2]}), None)
        if not selected and not project["autopilot"]:
            return await ask("改造后你希望这个空间用来做什么？" if zh else "What should this space do after the makeover?",
                       options, "clarify")
        selected = selected or "living_dining"
        if not state["answer_to"] or text not in options:
            assumptions.append(SPACES[selected][label_index])

        def clarify(item):
            functions = SPACES[selected][2]
            item["brief"].update(roomType=selected, functions=functions)
            item["room"].update(roomType=selected, functions=functions, confirmed=True)
            if assumptions:
                item["decisions"].append({"at": now(), "text": ("假设空间用途：" if zh else "Assumed room functions: ") + assumptions[0]})
            bump(item, "brief")
            bump(item, "room")
        await step("update_project", "确认空间用途" if zh else "Confirm room functions", clarify)

    if project["brief"]["roomType"] == "bedroom" and not project["room"]["confirmed"]:
        question = "窗下是暖气还是普通窗台？" if zh else "Is the piece below the window a heater or a simple ledge?"
        options = ["普通窗台", "暖气"] if zh else ["Just a ledge", "It is a heater"]
        pending = state["answer_to"]
        answer = text if pending and pending["question"] == question else None
        if not answer and not project["autopilot"]:
            return await ask(question, options, "clarify")
        if not answer:
            answer = "按暖气处理并预留空间" if zh else "Treat as a heater and leave clearance"
            assumptions.append(answer)

        def confirm(item):
            room = item["room"]
            room["confirmed"] = True
            room["questions"] = [{"id": "heater", "question": question, "options": options, "answer": answer}]
            if "heater" in answer.casefold() or "暖气" in answer:
                room["constraints"].append("织物远离暖气" if zh else "Keep textiles away from the heater")
            if not pending and item["autopilot"]:
                item["decisions"].append({"at": now(), "text": answer})
            bump(item, "room")
        await step("update_project", "确认现场限制" if zh else "Confirm room constraints", confirm)

    if not project["directions"] or is_stale(project, "directions"):
        def plan(item):
            names = ("暖调木色", "自然浅色") if zh else (
                "Window Cocoon — Rotated Japandi Sleep Platform", "Quiet Ryokan — Pale Oak Headboard Wall"
            )
            item["selectedDirectionId"] = None
            item["directions"] = [
                {"id": key("dir"), "name": name, "summary": name, "palette": [
                    {"name": "主色" if zh else "Base", "hex": colors[0]}, {"name": "点缀色" if zh else "Accent", "hex": colors[1]}],
                 "materials": ["木材", "天然织物"] if zh else ["Wood", "Natural textiles"],
                 "moves": [{"title": "理顺动线" if zh else "Improve circulation", "impact": "high", "cost": "low",
                            "rationale": "保留门窗前的空间" if zh else "Keep openings accessible"}],
                 "rationale": "结合空间的用途布置" if zh else "Organized around the room’s uses",
                 "estimatedCost": sum(product["price"] for product in candidates(item, zh)),
                 "layout": " · ".join(item["brief"]["functions"]) or ("保留原布局" if zh else "Keep the layout"),
                 "layoutChange": item["brief"]["intensity"] == "redesign",
                 "focalPoint": "主要活动区" if zh else "Main activity area", "pieces": [],
                 "lighting": "补充局部照明" if zh else "Add task light", "walls": "", "styling": "", "renderPrompt": ""}
                for name, colors in zip(names, [("#eadcc9", "#855b39"), ("#f3eee6", "#a9ad98")])
            ]
            bump(item, "directions")
        await step("generate_design_plan", "生成设计方向" if zh else "Generate design directions", plan)

    if not selected_direction(project):
        choice = next((item for item in project["directions"]
                       if item["name"].split(" — ")[0].casefold() in lowered or item["id"] in text), None)
        if not project["autopilot"] and not choice:
            return await ask("你想选哪个设计方向？" if zh else "Which design direction do you prefer?",
                       [item["name"].split(" — ")[0] for item in project["directions"]])
        direction = choice or project["directions"][0]
        direction_id = direction["id"]
        if project["autopilot"] and not choice:
            assumptions.append(direction["name"])

        def select(item):
            item["selectedDirectionId"] = direction_id
            if project["autopilot"] and not choice:
                item["decisions"].append({"at": now(), "text": ("自动选择：" if zh else "Automatically chose: ") + direction["name"]})
            bump(item, "directions")
        await step("select_direction", "选择设计方向" if zh else "Select direction", select)

    photo = photos[0]
    _, filename = photo["path"].split("/", 1)
    existing = bool(project["renders"])

    async def make_render(kind, artifact):
        render_id = key("render")

        def render(item):
            with Image.open(store.file_path(project_id, filename)) as image:
                buffer = BytesIO()
                preview = ImageEnhance.Color(image.convert("RGB")).enhance(0.82 if kind == "inspiration" else 1.08)
                preview.save(buffer, "JPEG")
            path = store.put_file(project_id, f"{render_id}.jpg", buffer.getvalue())
            item["renders"].append({
                "id": render_id, "kind": kind, "directionId": item["selectedDirectionId"],
                "photoId": photo["id"], "path": path, "model": "mock", "prompt": "",
                "revisionNote": state["text"] if existing and kind == "inspiration" else None,
                "productIds": [line["productId"] for line in item["shoppingList"]["lines"]] if kind == "shoppable" else [],
                "critique": None, "createdAt": now(), "runId": run_id,
            })
            bump(item, artifact)

        if kind == "inspiration":
            await step("render_concept", "生成测试灵感图" if zh else "Generate mock inspiration", render)
        else:
            await step("generate_room_image", "生成测试商品图" if zh else "Generate mock product render", render)

        def review(item):
            item["renders"][-1]["critique"] = {
                "structure": 8, "productFidelity": 8 if kind == "shoppable" else None,
                "designQuality": 8, "briefFit": 8, "issues": [], "fixInstructions": "", "pass": True,
            }
        await step("critique_render", "评审测试图片" if zh else "Review mock render", review)

    replace_rug = ("rug" in lowered or "地毯" in text) and project["shoppingList"] is not None
    if not replace_rug or is_stale(project, "inspiration"):
        await make_render("inspiration", "inspiration")
    if not project["shoppingList"] or is_stale(project, "shopping") or replace_rug:
        products = candidates(project, zh, replace_rug=replace_rug)

        def find(item):
            item["catalog"] = products
        await step("search_products", "读取测试商品" if zh else "Load mock products", find)

        def compare(item):
            for product in item["catalog"]:
                product["fit"] = {"score": 8, "reason": "匹配当前测试方案" if zh else "Matches the current sample design",
                                  "directionId": item["selectedDirectionId"]}
        await step("compare_products", "比较测试商品" if zh else "Compare mock products", compare)

        lines = [{"productId": product["id"], "qty": 1,
                  "placement": "依照方案摆放" if zh else "Place as shown in the design",
                  "why": "匹配色盘" if zh else "Fits the palette", "impact": "medium"} for product in products]
        result = validate(lines, project)
        if not lines or result["errors"]:
            emit(state, "validator", "; ".join(result["errors"]) or "No sample product fits the budget",
                 tool="optimize_budget", ok=False)
            say("测试商品无法满足当前需求，购物清单暂未更新。" if zh else "The sample catalog cannot satisfy the brief. The shopping list is still open.")
            return "running", steps

        def shopping(item):
            item["shoppingList"] = {
                "directionId": item["selectedDirectionId"], "budget": item["brief"]["budget"],
                "currency": currency, "createdAt": now(),
                **{name: result[name] for name in ("total", "lines", "breakdown", "warnings")},
            }
            bump(item, "shopping")
        await step("optimize_budget", "生成测试清单" if zh else "Build mock shopping list", shopping)
        await make_render("shoppable", "render")

        def tasks(item):
            previous = {task["id"]: task for task in item["tasks"]}
            plan = [("mock-prep", "测量房间" if zh else "Measure the room", "prep", [], None)]
            for line in item["shoppingList"]["lines"]:
                pid = line["productId"]
                title = line["product"]["name"]
                plan.append((f"buy-{pid}", ("购买 " if zh else "Buy ") + title, "purchase", ["mock-prep"], pid))
            for line in item["shoppingList"]["lines"]:
                pid, title = line["productId"], line["product"]["name"]
                if pid == "mock-throw":
                    task_title = "布置针织毯" if zh else "Style the throw"
                else:
                    task_title = ("布置 " if zh else "Place ") + title
                plan.append((f"place-{pid}", task_title, "setup", [f"buy-{pid}"], pid))
            item["tasks"] = [
                {"id": identifier, "title": title, "detail": "", "phase": phase, "order": index,
                 "dependsOn": deps, "productId": pid, "minutes": 5,
                 "done": previous.get(identifier, {}).get("done", False),
                 "doneAt": previous.get(identifier, {}).get("doneAt")}
                for index, (identifier, title, phase, deps, pid) in enumerate(plan)
            ]
            bump(item, "tasks")
        await step("create_tasks", "生成执行任务" if zh else "Create tasks", tasks)

    concept = selected_direction(project)["name"].split(" — ")[0]
    shopping = project["shoppingList"]
    summary = (f"{concept}方案已就绪：{len(shopping['lines'])} 项商品，合计 {shopping['total']:.2f} 元。"
               if zh else f"Your {concept} plan is ready: {len(shopping['lines'])} pieces, {currency} {shopping['total']:.2f} total.")
    if assumptions:
        summary += ("\n我的假设：" if zh else "\nAssumptions I made: ") + " · ".join(assumptions)
    say(summary)
    return "running", steps
