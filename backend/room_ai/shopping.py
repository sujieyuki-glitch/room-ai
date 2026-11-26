import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

MUST_HAVE = (
    (r"blanket|throw|cozy layer|毛毯|盖毯", {"throw", "bedspread", "faux_fur"}),
    (r"rug|carpet|mat|地毯|地垫", {"rug", "faux_fur", "bath_mat"}),
    (r"lamp|lighting|light|照明|灯", {"table_lamp", "floor_lamp", "pendant_light", "wall_light"}),
    (r"pillow|cushion|抱枕|靠垫", {"cushion", "cushion_cover"}),
    (r"curtain|drape|窗帘", {"curtain", "shower_curtain"}),
    (r"plant|greenery|绿植", {"plant"}),
    (r"storage|basket|收纳", {"storage", "bath_storage"}),
    (r"sofa|couch|seating|沙发", {"sofa", "armchair"}),
    (r"dining|table|餐桌", {"dining_table"}),
    (r"towel|毛巾", {"towels"}),
    (r"bedding|duvet|comforter|sheet|床品", {"duvet_cover", "bedspread", "fitted_sheet"}),
    (r"art|wall decor|poster|挂画", {"wall_decor"}),
)
BEDDING = {"duvet_cover", "fitted_sheet", "bedspread"}
BED_SIZES = {"twin": "twin|single", "full": "full|double", "queen": "queen", "king": "king"}


SOCKET = re.compile(r"(?<![A-Z0-9])(E26|E12|E14|E27|GU10|GU5\.3|G9)(?![A-Z0-9])", re.I)


def lamp_socket(product):
    match = SOCKET.search(product["name"] + " " + product["type"])
    return match[1].upper() if match else None


def bedding_fit(product, bed, currency):
    size = product["size"]
    if bed not in BED_SIZES or not size:
        return None
    if currency == "CNY" and not any(re.search(pattern, size, re.I) for pattern in BED_SIZES.values()):
        # Mainland listings often state textile dimensions in cm, which do not identify a mattress class.
        return None
    return bool(re.search(BED_SIZES[bed], size, re.I))


def money(value):
    return Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def validate(items, project):
    currency = "CNY"
    catalog = {product["id"]: product for product in project["catalog"]}
    brief, room = project["brief"], project["room"] or {}
    errors, warnings, lines = [], [], []
    totals = Counter()
    quantities = Counter()
    seen = set()
    bed = room.get("bedSize", "unknown")

    for item in items:
        product_id = item["productId"]
        product = catalog.get(product_id)
        if not product:
            errors.append(f"Unknown product {product_id}")
            continue
        if product_id in seen:
            errors.append(f"Duplicate product {product_id}")
            continue
        seen.add(product_id)
        count = item["qty"]
        if not 1 <= count <= 6:
            errors.append(f"Invalid quantity for {product_id}: {count}")
            continue
        category = product["category"]
        line_total = money(Decimal(str(product["price"])) * count)
        totals[category] += line_total
        quantities[category] += count
        lines.append({**item, "product": product, "lineTotal": float(line_total)})
        if category in BEDDING:
            fits = bedding_fit(product, bed, currency)
            if fits is False:
                errors.append(f"{product['name']} does not fit a {bed} bed")
            elif fits is None and (bed == "unknown" or currency == "CNY"):
                warnings.append(f"Confirm bed size before buying {product['name']}")
        searchable = " ".join(product[field] for field in ("name", "type", "colour")).casefold()
        for term in brief["avoid"]:
            if term.strip() and term.casefold() in searchable:
                errors.append(f"{product['name']} conflicts with avoid term {term!r}")
        room_type = brief.get("roomType") or room.get("roomType")
        if room_type == "bathroom" and category in {"table_lamp", "floor_lamp"}:
            errors.append(f"{product['name']} is a plug-in lamp; use existing bathroom fixtures")
        if brief["rental"] and category in {"wall_decor", "curtain"}:
            warnings.append(f"{product['name']}: use rental-safe mounting")

    lamps = quantities["table_lamp"] + quantities["floor_lamp"]
    listed_sockets = {lamp_socket(line["product"]) for line in lines
                      if line["product"]["category"] in {"table_lamp", "floor_lamp"}}
    listed_sockets.discard(None)
    default_sockets = {"E27", "E14"}
    supported_sockets = listed_sockets or default_sockets
    for line in lines:
        product = line["product"]
        if product["category"] != "bulb":
            continue
        socket = lamp_socket(product)
        if lamps and socket and socket not in supported_sockets:
            errors.append(f"{product['name']} is not compatible with {'/'.join(sorted(supported_sockets))} lamps")
        if not lamps:
            warnings.append(f"Confirm an existing fixture for {product['name']}")
    if room and quantities["table_lamp"] > room.get("lampSurfaces", 0):
        errors.append("There are more table lamps than available lamp surfaces")
    if lamps and quantities["bulb"] > lamps:
        warnings.append("There are more bulbs than lamps; confirm whether spares are useful")
    if quantities["duvet_cover"] > 1:
        warnings.append("Confirm whether a spare duvet cover is intentional")
    inserts = sum(line["qty"] for line in lines if line["product"]["category"] == "cushion"
                  and re.search(r"inner|insert", line["product"]["type"], re.I))
    if quantities["cushion_cover"] > inserts:
        warnings.append("Cushion covers require inserts unless the room already has them")
    if quantities["dining_table"] and quantities["dining_chair"] < 2:
        warnings.append("Confirm that existing dining chairs are available")
    for term in brief["mustHave"]:
        categories = next((cats for pattern, cats in MUST_HAVE if re.search(pattern, term, re.I)), None)
        if categories and not any(quantities[category] for category in categories):
            errors.append(f"Must-have {term!r} needs one of {', '.join(sorted(categories))}")

    total = sum(totals.values(), Decimal(0))
    budget = brief["budget"]
    if budget is not None and lines and total < Decimal(str(budget)) * Decimal("0.60"):
        warnings.append(f"Uses {currency} {total} of {currency} {budget}; confirm that this level of spending is intentional")
    alternatives = []
    if budget is not None and total > Decimal(str(budget)):
        errors.append(f"Total {currency} {total} exceeds budget {currency} {budget}")
        for line in sorted(lines, key=lambda value: -value["lineTotal"])[:3]:
            current = line["product"]
            candidates = [product for product in catalog.values()
                          if product["category"] == current["category"] and product["price"] < current["price"]
                          and product["id"] not in seen
                          and (product["category"] not in BEDDING or bedding_fit(product, bed, currency) is not False)]
            if candidates:
                alternatives.append({"replace": current["id"], "with": [
                    {field: product[field] for field in ("id", "name", "price")}
                    for product in sorted(candidates, key=lambda item: (-(item.get("fit") or {}).get("score", 0), item["price"]))[:3]
                ]})
    return {
        "errors": errors, "warnings": warnings, "lines": lines, "total": float(total), "alternatives": alternatives,
        "breakdown": [{"category": category, "amount": float(amount)}
                      for category, amount in totals.most_common()],
    }
