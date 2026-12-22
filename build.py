"""Step 3. Put every photo in one place, write the spreadsheet and measure how good it is.

    python build.py

Writes receipts.xlsx and page/index.html. It stops with an error if a photo is lost or ends up in
two places.
"""
import base64
import collections
import csv
import difflib
import hashlib
import io
import json
import re
from pathlib import Path

import xlsxwriter
from PIL import Image, ImageOps

import read
from check import check, meaning, money

HERE = Path(__file__).parent
SAME_PHOTO = 20  # of 256 bits. In this set, repeats differ in 0 to 9 and everything else in 46 or more
PRACTICE = "validation"  # the rules were written looking only at these 100
FIELDS = ["subtotal", "discount", "service", "tax", "total", "paid", "change"]

# The receipts that can be opened on the page, with the part of the photo to show
WHOLE = (0, 0, 1, 1)
SHOW = {
    "validation-006": (0, .03, 1, .97), "train-102": (0, .03, 1, .97), "validation-068": (.1, .04, .86, .76), "test-005": (.08, .26, .92, .78),
    "train-272": WHOLE, "train-218": WHOLE, "validation-015": (.17, 0, .77, 1), "test-004": (0, .04, 1, .94),
    "validation-094": (0, .05, 1, 1), "validation-021": WHOLE, "test-014": (.18, .04, .88, .84), "validation-091": WHOLE,
    "validation-034": WHOLE, "validation-062": (.04, .1, .83, .97), "validation-095": (.2, .22, .78, .82), "validation-020": (0, .02, 1, .82),
}
PAIR = ("test-028", "train-589")
MISREAD = (("test-011", 0), ("test-065", 0), ("test-086", 0), ("test-098", 0))  # receipt and product


# ---------------------------------------------------------------- what the public labels say

def as_list(x):
    return x if isinstance(x, list) else [] if x is None else [x]


def written_by_people(labels):
    """The products and the amounts people wrote down for this receipt, to measure against."""
    parsed = json.loads(labels.as_py())["gt_parse"]
    total, sub = (parsed.get(k) if isinstance(parsed.get(k), dict) else {} for k in ("total", "sub_total"))
    menu = [item for item in as_list(parsed.get("menu")) if isinstance(item, dict)]

    def added(*values):
        return sum(abs(money(v) or 0) for value in values for v in as_list(value)) or None

    products = []
    for item in menu:
        for part in (item, *(s for s in as_list(item.get("sub")) if isinstance(s, dict))):
            products += [abs(money(v) or 0) for v in as_list(part.get("price"))[:1]]
    totals = as_list(total.get("total_price"))
    return menu, {
        "subtotal": added(*as_list(sub.get("subtotal_price"))[:1]),
        "discount": added(sub.get("discount_price")),
        "service": added(sub.get("service_price")),
        "tax": added(sub.get("tax_price")),
        "total": money(totals[-1]) if totals else None,
        "paid": added(total.get("cashprice"), total.get("creditcardprice"), total.get("emoneyprice")),
        "change": added(total.get("changeprice")),
        "products": sorted(x for x in products if x),
    }


# ---------------------------------------------------------------- repeats

def fingerprint(photo, n=16):
    """256 bits: whether each patch of the photo is lighter than the one on its left."""
    small = photo.convert("L").resize((n + 1, n), Image.LANCZOS).tobytes()
    return sum((small[y * (n + 1) + x + 1] > small[y * (n + 1) + x]) << (y * n + x) for y in range(n) for x in range(n))


def looks_like(a, b):
    """Two different photos with the same products, total and payment."""
    total = a["amounts"].get("total")
    if not total or any(a["amounts"][k] != b["amounts"].get(k) for k in ("total", "paid", "change")) or a["prices"] != b["prices"]:
        return False
    return difflib.SequenceMatcher(None, a["names"], b["names"]).ratio() >= 0.8


# ---------------------------------------------------------------- every photo to one place

def examine(reading):
    amounts, works, reasons = check(reading)
    products = reading["products"] if reading else []
    return {"reading": reading, "amounts": amounts, "works": works, "reasons": reasons,
            "names": " ".join(p["name"].lower() for p in products),
            "prices": sorted(x for x in (money(p["amount"]) for p in products) if x)}


def word_of(label):
    """'PB-1 10%' and 'pb-1' are the same word."""
    return re.sub(r"[^a-z0-9]|\b\d+\b", "", label.lower())


with (HERE / "words.csv").open(encoding="utf-8", newline="") as f:
    EXPLAINED = list(csv.DictReader(f))
WORDS = {(word_of(row["word"]), word_of(row["after"])): row["means"] for row in EXPLAINED}


def explain(reading, words=WORDS):
    """The same reading, with what a person answered about the words the rules don't know."""
    if not reading:
        return reading
    rows, above, kind_above = [], "", None
    for row in reading["rows"]:
        word = word_of(row["label"])
        kind = words.get((word, above)) or words.get((word, ""))  # OTHERS after SERVICE is not OTHERS after BEVERAGES
        kind = kind_above if kind == "row above" else kind
        above, kind_above = word, kind or meaning(row["label"])
        rows.append({**row, "kind": kind} if kind else row)
    return {**reading, "rows": rows}


def let_in(answer, freed):
    """How many of the receipts that went in with a person's answers would still wait without this one."""
    others = {k: v for k, v in WORDS.items() if k != (word_of(answer["word"]), word_of(answer["after"]))}
    return sum(all(examine(explain(look["reading"], others))["reasons"] for look in r["looks"]) for r in freed)


def load():
    looks, blame = collections.defaultdict(list), lambda look: len(look["reasons"])
    for line in read.OUT.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        looks[entry["id"]].append(examine(entry["reading"]))
    receipts = []
    for key, image, labels in read.receipts():
        if key not in looks:
            continue
        file = image.as_py()["bytes"]
        photo = ImageOps.exif_transpose(Image.open(io.BytesIO(file))).convert("RGB")
        menu, truth = written_by_people(labels)
        closer = min(looks[key], key=blame)  # in a tie, the first one stays
        final = min([closer, *(examine(explain(look["reading"])) for look in looks[key])], key=blame)
        receipts.append({
            **final, "id": key, "number": len(receipts) + 1, "practice": key.startswith(PRACTICE), "menu": menu, "truth": truth,
            "looks": looks[key], "first": looks[key][0], "closer": closer,
            "file": hashlib.sha1(file).digest(), "print": fingerprint(photo), "photo": photo if key in SHOW or key in PAIR else None,
        })
    return receipts


def place(receipts):
    """The sheet, a person, or already in. Every photo goes to one of the three, and only one."""
    for i, r in enumerate(receipts):
        before = receipts[:i]
        r["twin"] = next((o for o in before if (o["print"] ^ r["print"]).bit_count() <= SAME_PHOTO), None)
        if r["twin"]:
            r["place"] = "repeat"
            continue
        r["alike"] = next((o for o in before if not o["twin"] and looks_like(o, r)), None)
        if r["alike"]:
            r["reasons"] = [*r["reasons"], f"Could be the same receipt as photo {r['alike']['number']}"]
        r["place"] = "person" if r["reasons"] else "sheet"
    places = {name: [r for r in receipts if r["place"] == name] for name in ("sheet", "person", "repeat")}
    assert sum(map(len, places.values())) == len(receipts), "a photo was lost"
    return places


# ---------------------------------------------------------------- how good is it

def plain(x):
    return str(int(x)) if x == int(x) else str(x)


def judge(receipts):
    """Notes in each look which amounts are wrong and which are missing.

    An amount that matches the public labels is right. When it doesn't, or the labels don't have it,
    the photo decides: photo-check.csv has each of those, with what is printed.
    """
    with (HERE / "photo-check.csv").open(encoding="utf-8", newline="") as f:
        seen = {(row["id"], row["amount"], row["read"]): row["reading_is"] for row in csv.DictReader(f)}
    pending = []
    for r in receipts:
        for look in (r["first"], r["closer"], r):
            read_here = {k: plain(look["amounts"].get(k) or 0) for k in FIELDS if (r["truth"][k] or 0) != (look["amounts"].get(k) or 0)}
            if r["truth"]["products"] != (prices := sorted(abs(x) for x in look["prices"])):
                read_here["products"] = " ".join(map(plain, prices))
            verdicts = {k: seen.get((r["id"], k, value), "not looked at") for k, value in read_here.items()}
            look["wrong"] = [k for k, verdict in verdicts.items() if verdict in ("wrong", "not looked at")]
            look["missing"] = [k for k, verdict in verdicts.items() if verdict == "missing"]
            if r["place"] != "repeat":
                pending += [(r["id"], k, read_here[k], r["place"]) for k, verdict in verdicts.items() if verdict == "not looked at"]
    return sorted(set(pending))


def stages(receipts):
    """The same photos without checks and with each step. Only the ones that were not used to write the rules."""
    measured = [r for r in receipts if not r["practice"] and r["place"] != "repeat"]
    error = lambda look: bool(look["wrong"] or look["missing"])
    rows = []
    for name, look, checked in (
            ("Everything goes in", lambda r: r["first"], False),
            ("Only what adds up", lambda r: r["first"], True),
            ("A second look at the rest", lambda r: r["closer"], True),
            (f"{len(WORDS)} labels explained, once", lambda r: r, True)):
        entered = [look(r) for r in measured if not checked or not (look(r)["reasons"] or r["alike"])]
        rows.append({"name": name, "right": sum(not error(x) for x in entered), "error": sum(map(error, entered)),
                     "wrong": sum(bool(x["wrong"]) for x in entered), "waiting": len(measured) - len(entered)})
    return len(measured), rows


def blind(receipts):
    """Names and quantities: no sum checks them, so compare them with the labels."""
    simple = lambda text: re.sub(r"[^a-z0-9]+", "", text.lower())
    number = lambda text: (re.search(r"\d+", str(text or "")) or [None])[0]
    names, quantities, differ = [], [], []
    for r in receipts:
        if r["practice"] or r["place"] != "sheet" or len(r["menu"]) != len(r["reading"]["products"]):
            continue
        for item, product in zip(r["menu"], r["reading"]["products"]):
            if name := " ".join(str(x) for x in as_list(item.get("nm"))):
                names.append(simple(name) == simple(product["name"]))
                if not names[-1]:
                    differ.append((r["id"], name, product["name"]))
            if quantity := number((as_list(item.get("cnt")) or [None])[0]):
                quantities.append(quantity == number(product["quantity"]))
    return {"names": [sum(names), len(names)], "quantities": [sum(quantities), len(quantities)]}, differ


# ---------------------------------------------------------------- the spreadsheet

def workbook(receipts, places):
    book = xlsxwriter.Workbook(HERE / "receipts.xlsx")
    book.formats[0].set_font_name("Arial")
    style = lambda **more: book.add_format({"font_name": "Arial", "font_size": 10, "valign": "top", **more})
    text, amount, wrap = style(), style(num_format="#,##0"), style(text_wrap=True)
    head, title = style(bold=True, bg_color="#E8EEF7", text_wrap=True, bottom=1), style(bold=True, font_size=14)
    strong = style(bold=True, num_format="#,##0", top=1)

    keys = ["subtotal", "discount", "service", "tax", "rounding", "total", "paid", "change"]
    amounts = [(k.capitalize(), 11, amount) for k in keys]
    values = lambda r: [r["amounts"].get(k) for k in keys]
    tabs = [
        ("Receipts", [("Photo", 8, text), *amounts, ("Confirmed by", 28, text), ("File", 15, text)],
         [[r["number"], *values(r), confirmed(r), r["id"]] for r in places["sheet"]]),
        ("Products", [("Photo", 8, text), ("Quantity", 10, text), ("Product", 44, wrap), ("Unit price", 12, amount), ("Amount", 12, amount)],
         [[r["number"], p["quantity"], p["name"], money(p["unit_price"]), money(p["amount"])] for r in places["sheet"] for p in r["reading"]["products"]]),
        ("For a person", [("Photo", 8, text), ("Why", 52, wrap), *amounts, ("File", 15, text)],
         [[r["number"], "; ".join(r["reasons"]), *values(r), r["id"]] for r in places["person"]]),
        ("Already in", [("Photo", 8, text), ("Same photo as", 14, text), ("Total", 12, amount), ("File", 15, text)],
         [[r["number"], r["twin"]["number"], r["twin"]["amounts"].get("total"), r["id"]] for r in places["repeat"]]),
    ]
    summary = book.add_worksheet("Summary")
    last = {}
    for name, columns, rows in tabs:
        sheet = book.add_worksheet(name)
        for c, (label, width, form) in enumerate(columns):
            sheet.set_column(c, c, width, form)
            sheet.write_string(0, c, label, head)
        for i, row in enumerate(rows, 1):
            for c, value in enumerate(row):
                if value not in (None, ""):
                    # As text when it comes from a receipt: a name that starts with = is not a formula
                    (sheet.write_string if isinstance(value, str) else sheet.write_number)(i, c, value, columns[c][2])
        sheet.freeze_panes(1, 1)
        sheet.autofilter(0, 0, len(rows), len(columns) - 1)
        last[name] = len(rows) + 1

    summary.set_column(0, 0, 48, text)
    summary.set_column(1, 2, 16, amount)
    summary.write_string(0, 0, f"{len(receipts):,} photos of receipts", title)
    for c, label in enumerate(("Where each photo went", "Photos", "Total, rupiah")):
        summary.write_string(2, c, label, head)
    for i, (label, tab, column, key) in enumerate((("In the sheet", "Receipts", "G", "sheet"), ("For a person", "For a person", "H", "person"),
                                                   ("Already in", "Already in", "C", "repeat")), 3):
        summary.write_string(i, 0, label, text)
        summary.write_formula(i, 1, f"=COUNT('{tab}'!A2:A{last[tab]})", amount, len(places[key]))
        summary.write_formula(i, 2, f"=SUM('{tab}'!{column}2:{column}{last[tab]})", amount, added_up(places[key]))
    summary.write_string(6, 0, "All", strong)
    summary.write_formula(6, 1, "=SUM(B4:B6)", strong, len(receipts))
    summary.write_formula(6, 2, "=SUM(C4:C6)", strong, sum(map(added_up, places.values())))
    summary.write_string(7, 0, "Photos received", text)
    summary.write_number(7, 1, len(receipts), amount)
    summary.write_string(8, 0, "Not accounted for", text)
    summary.write_formula(8, 1, "=B8-B7", amount, 0)
    summary.write_string(10, 0, "Why a photo waits for a person", head)
    summary.write_string(10, 1, "Photos", head)
    for i, (reason, count) in enumerate(waiting(places), 11):
        summary.write_string(i, 0, reason, text)
        summary.write_formula(i, 1, f"=COUNTIF('For a person'!B2:B{last['For a person']},\"*\"&A{i + 1}&\"*\")", amount, count)
    for i, note in enumerate((
            "Some photos wait for more than one reason.",
            "Amounts in Indonesian rupiah, copied from the photo. The total of a photo that waits for a person may be wrong.",
            "The photos have the shop, the address and the date blurred, so the sheet has no columns for them.",
            "Photos: CORD v2, by NAVER CLOVA, CC BY 4.0, https://github.com/clovaai/cord"), 12 + len(waiting(places))):
        summary.write_string(i, 0, note, text)
    book.close()


def added_up(rows):
    return sum((r["twin"] or r)["amounts"].get("total") or 0 for r in rows)


def confirmed(r):
    """The sums that work on this receipt."""
    called = {"products": "products", "sums": "subtotal", "payment": "payment"}
    return ", ".join(called[k] for k, ok in r["works"].items() if ok)


def waiting(places):
    """How many photos wait for each reason, without the detail of each one."""
    simple = lambda reason: re.sub(r"^(Unknown row|Could be the same receipt).*", r"\1", reason)
    return collections.Counter(reason for r in places["person"] for reason in {simple(x) for x in r["reasons"]}).most_common()


# ---------------------------------------------------------------- the page

def webp(photo, part, side=1100, quality=52):
    w, h = photo.size
    photo = photo.crop((round(part[0] * w), round(part[1] * h), round(part[2] * w), round(part[3] * h)))
    photo.thumbnail((side, side), Image.LANCZOS)
    out = io.BytesIO()
    photo.save(out, "WEBP", quality=quality, method=6)  # without the metadata of the original
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode()


def page(receipts, places):
    by_id = {r["id"]: r for r in receipts}
    shown = [by_id[k] for k in SHOW if k in by_id]
    measured, steps = stages(receipts)
    freed = [r for r in places["sheet"] if r["closer"]["reasons"]]
    data = {
        "places": [{"place": name, "photos": len(rows), "money": added_up(rows)} for name, rows in places.items()],
        "receipts": [{"number": r["number"], "place": r["place"], "photo": webp(r["photo"], SHOW[r["id"]]), "reading": r["reading"]} for r in shown],
        "measured": measured, "stages": steps,
        "reasons": [{"name": name, "photos": n} for name, n in waiting(places)],
        "words": [{**answer, "photos": let_in(answer, freed)} for answer in EXPLAINED], "freed": len(freed),
        "pair": [{"number": by_id[k]["number"], "total": by_id[k]["amounts"]["total"], "photo": webp(by_id[k]["photo"], WHOLE, 640)} for k in PAIR if k in by_id],
        "rows": [{"number": r["number"], **r["amounts"], "by": confirmed(r)}
                 for r in sorted([r for r in shown if r["place"] == "sheet"][:6], key=lambda r: r["number"])],
        "same_file": sum(r["file"] == r["twin"]["file"] for r in places["repeat"]),
        "blind": blind(receipts)[0],
        "misread": [[" ".join(as_list(by_id[k]["menu"][n]["nm"])), by_id[k]["reading"]["products"][n]["name"]] for k, n in MISREAD if k in by_id],
    }
    here = HERE / "page"
    face = "@font-face{font-family:'IBM Plex Sans';font-weight:%d;font-display:swap;src:url(data:font/woff2;base64,%s) format('woff2')}\n"
    fonts = "".join(face % (w, base64.b64encode((here / "fonts" / f"ibm-plex-sans-{w}.woff2").read_bytes()).decode()) for w in (400, 500, 600))
    html = (here / "template.html").read_text(encoding="utf-8")
    for mark, value in (("/*FONTS*/", fonts), ("/*CHECK*/", (here / "check.js").read_text(encoding="utf-8")),
                        ("/*DATA*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))):
        assert html.count(mark) == 1, mark
        html = html.replace(mark, value)
    (here / "index.html").write_text(html, encoding="utf-8", newline="\n")
    return data


def main():
    receipts = load()
    (read.DATA / "checked.json").write_text(json.dumps(  # for page/test-check.mjs
        [{"id": r["id"], **{k: look[k] for k in ("reading", "amounts", "works", "reasons")}} for r in receipts for look in (r["first"], r["closer"], r)],
        ensure_ascii=False), encoding="utf-8")
    places = place(receipts)
    pending = judge(receipts)
    workbook(receipts, places)
    data = page(receipts, places)

    print(f"{len(receipts):,} photos:", ", ".join(f"{len(rows)} {name}" for name, rows in places.items()))
    print(f"On the {data['measured']} that were not used to write the rules:")
    for row in data["stages"]:
        print(f"  {row['name']:<32}{row['right']:>5} right, {row['error']:>3} with an error ({row['wrong']} with a wrong number), {row['waiting']:>4} waiting")
    print("  Right: names {names[0]} of {names[1]}, quantities {quantities[0]} of {quantities[1]}".format(**data["blind"]))
    if pending:
        print(len(pending), "amounts that nobody has looked at:", dict(collections.Counter(place for *_, place in pending)))


if __name__ == "__main__":
    main()
