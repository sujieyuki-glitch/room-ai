from .shopping import MUST_HAVE
import re

SPACES = {
    "bedroom": ("Bedroom", "卧室", ["Sleep"], ["throw", "rug", "table_lamp"]),
    "living_room": ("Living room", "客厅", ["Relax"], ["throw", "rug", "floor_lamp"]),
    "dining": ("Dining area", "餐区", ["Dine"], ["dining_table", "dining_chair", "rug"]),
    "living_dining": ("Living + dining", "客餐厅", ["Relax", "Dine"], ["sofa", "dining_table", "dining_chair", "throw", "rug"]),
    "bathroom": ("Bathroom", "浴室", ["Get ready"], ["towels", "bath_mat", "bath_storage"]),
    "other": ("Other space", "其他空间", [], ["throw", "storage", "rug"]),
}

PRODUCTS = {
    "throw": ("Mock knitted throw", "测试针织毯", 19.99),
    "rug": ("Mock flatwoven rug", "测试平织地毯", 19.99),
    "floor_lamp": ("Mock reading lamp E27", "测试落地阅读灯 E27", 14.99),
    "table_lamp": ("Mock table lamp E27", "测试台灯 E27", 12.49),
    "sofa": ("Mock compact sofa", "测试小型沙发", 24.99),
    "dining_table": ("Mock dining table", "测试餐桌", 14.99),
    "dining_chair": ("Mock dining chair", "测试餐椅", 9.99),
    "storage": ("Mock storage basket", "测试收纳篮", 5.99),
    "bath_storage": ("Mock bathroom storage", "测试浴室收纳", 9.99),
    "bath_mat": ("Mock bath mat", "测试浴室垫", 9.99),
    "towels": ("Mock towel set", "测试毛巾组", 12.99),
    "cushion": ("Mock cushion insert", "测试靠垫", 5.99),
    "curtain": ("Mock curtain", "测试窗帘", 9.99),
    "plant": ("Mock plant", "测试绿植", 5.99),
    "wall_decor": ("Mock wall art", "测试装饰画", 5.99),
    "duvet_cover": ("Mock duvet cover", "测试被套", 19.99),
}


def candidates(project, zh, *, replace_rug=False):
    brief = project["brief"]
    shop = "https://www.ikea.cn/cn/zh"
    room = brief["roomType"] or project["room"]["roomType"]
    preferred = SPACES.get(room, SPACES["other"])[3]
    required = []
    for phrase in brief["mustHave"]:
        match = next((categories for pattern, categories in MUST_HAVE if re.search(pattern, phrase, re.I)), set())
        if room == "bathroom":
            match -= {"table_lamp", "floor_lamp"}
        category = next((category for category in [*preferred, *PRODUCTS] if category in match), None)
        if category:
            required.append(category)
    categories = list(dict.fromkeys([*required, *preferred]))
    items = []
    spent = 0
    for category in categories:
        english, chinese, price = PRODUCTS[category]
        title = chinese if zh else english
        variant = replace_rug and category == "rug"
        if variant:
            title = "测试羊毛地毯" if zh else "Mock wool rug"
        cents = round(price * 100)
        budget = brief["budget"]
        if budget is not None and spent + cents > round(budget * 100):
            continue
        spent += cents
        items.append({"id": "mock-" + category + ("-wool" if variant else ""), "name": title, "category": category,
                      "price": price, "type": category.replace("_", " ").capitalize() + " (mock catalog)", "colour": "Cream",
                      "size": project["room"]["bedSize"] if category == "duvet_cover" else "", "rating": "", "material": "",
                      "image": "/mock-product.svg", "url": f"{shop}/p/mock-{category}-0/",
                      "retailer": "IKEA China", "fit": None})
    return items
