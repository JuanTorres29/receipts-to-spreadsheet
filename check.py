"""Step 2. Decide which receipts can go into the books and which need a person.

The model only copies what is printed. Every decision is made here, with sums anyone can repeat:

    products   they add up to the subtotal, or to the total
    sums       subtotal, discount, service and tax lead to the total
    payment    what was paid minus the change is the total

A receipt goes in only if every sum it allows works and every row was understood. Everything else
waits for a person, with the reason written down.
"""
import re

ROUNDING = 99  # rupiah: cash totals are rounded to the nearest 100

# What each printed label means. The first match wins; a label that is not here goes to a person.
KINDS = [
    ("count", r"item|qty|jumlah|pcs|pax|\bqt\b"),
    ("change", r"chang|kembali|kmbl"),
    ("rounding", r"round|bulat"),
    ("subtotal", r"sub|^net|before tax|dpp"),
    ("service", r"\bser?v|\bsv?c|srv"),
    ("discount", r"dis[ck]|promo|voucher|member|club|hemat|potongan"),
    ("tax", r"total tax"),
    ("total", r"t\s*o\s*t\s*a\s*l|^tl$|amount due"),
    ("tax", r"tax|pb\s*[1il]|ppn|pajak|p\W*rest|\bvat\b"),
    ("paid", r"cash|tunai|bayar|tender|paid|card|kartu|visa|master|debi|[ck]redi|edc|bca|mandiri|bni|\bbri\b|cimb"
             r"|ovo|go-?\s?pay|dana\b|linkaja|flazz|gift|e-?money|payment"),
]


def money(text):
    """'16,500', '35.000,00', 'Rp 1.234.567' or '154 000' -> number. Nothing printed -> None."""
    text = str(text or "")
    found = re.findall(r"\d{1,3}(?: \d{3})+(?![\d.,%])|\d[\d.,]*(?!\d|[.,]|\s*%)", text)
    if not found:
        return None
    digits = max(found, key=len).replace(" ", "")
    cents = re.search(r"[.,](\d{1,2})$", digits)
    value = int(re.sub(r"[.,]", "", digits[: cents.start()] if cents else digits) or 0)
    if cents:
        value += int(cents[1]) / 10 ** len(cents[1])
    negative = re.search(r"-\s*(?:rp)?[.\s]*\d|\d\s*-\s*$|\(\s*(?:rp)?[.\s]*\d|\d\s*\)\s*$", text, re.I)
    return -value if negative else value


def meaning(label):
    return next((kind for kind, pattern in KINDS if re.search(pattern, label.lower())), None)


def same(a, b):
    return abs(a - b) <= ROUNDING


def understand(rows):
    """Gives each printed row a meaning. Returns the amounts by kind, and the rows nobody has explained."""
    known = {kind: [] for kind in ("subtotal", "discount", "service", "tax", "rounding", "total", "paid", "change")}
    strange = []
    for row in rows:
        label = re.sub(r"\s+", " ", row["label"].strip())
        amount = money(row["amount"])
        if amount is None:  # 'Pay Cash 50.000' in one piece
            glued = re.search(r"[a-z].*?\s(\d{1,3}(?:[.,]\d{3})+)$", label, re.I)
            amount = money(glued[1]) if glued else None
        if not amount:
            continue
        kind = row.get("kind") or meaning(label)  # row["kind"]: a person explained it
        if kind == "group":
            continue  # 'FOOD   757,000' is already inside the subtotal
        if kind == "count":
            if amount < 1000:
                continue
            kind = "subtotal"  # 'ITEMS: 13   561,800'
        if amount < 0 and kind in (None, "paid") and not known["total"]:
            kind = "discount"  # 'BCA PAY (60.000)' before the total
        if kind is None and known["total"]:
            kind = "paid"  # after the total there are only payments
        if kind:
            known[kind].append(amount)
        else:
            strange.append((label or "a row without a name", amount))
    # With two totals, the last one is the one to pay: the others are steps on the way
    known["subtotal"] += known["total"][:-1]
    known["total"] = known["total"][-1:]
    return known, strange


def ways(amounts):
    """An amount can be printed twice, so try them all together and one by one."""
    amounts = [abs(x) for x in amounts]
    return list(dict.fromkeys([sum(amounts), *amounts]))


def tax_is_inside(tax, total):
    """5,455 inside 60,000: the price already had its 10% tax (11% in later receipts)."""
    return any(same(tax, total * rate / (1 + rate)) for rate in (0.10, 0.11))


def check(reading):
    """Returns the amounts, the result of each sum and the reasons to stop."""
    if not reading:
        return {}, {}, ["The photo could not be read"]

    products = [x for x in (money(p["amount"]) for p in reading["products"]) if x is not None]
    net = sum(products)
    known, strange = understand(reading["rows"])
    service, tax, rounding = (sum(known[k]) for k in ("service", "tax", "rounding"))
    extras = service + tax + rounding
    payments = [(paid, change, paid - change) for paid in ways(known["paid"]) for change in ways(known["change"]) if paid]

    def leads_to(total, base, off):
        return (
            same(base - off + extras, total)
            or (tax and same(base - off + service + rounding, total) and tax_is_inside(tax, total))
            or (off and same(base + extras, total) and (same(net, base) or same(net - off, base)))
        )

    total = known["total"][0] if known["total"] else None
    bases = known["subtotal"] or [net]
    if not total:  # some tills print no total: it counts only if the payment and the sums give the same one
        total = next((due for _, _, due in payments for base in bases for off in ways(known["discount"])
                      if due > 0 and leads_to(due, base, off)), None)

    # A nameless row that repeats a number already read adds nothing
    strange = [(label, amount) for label, amount in strange if not any(same(amount, x) for x in (total or 0, *bases))]
    works = {}
    off = ways(known["discount"])[0]
    paid, change = (payments[0][0], payments[0][1]) if payments else (None, sum(abs(x) for x in known["change"]))

    if total:
        # The products against the subtotal, or against the total when there is no subtotal
        if products:
            goals = [x for o in ways(known["discount"]) for x in (total, total - extras, total + o, total + o - extras)]
            goals += [x for o in ways(known["discount"]) for sub in known["subtotal"] for x in (sub, sub + o, sub - o)]
            works["products"] = any(same(net, goal) for goal in goals)
        # Subtotal, discount, service and tax against the total
        if known["subtotal"] or extras or off:
            good = [o for base in bases for o in ways(known["discount"]) if leads_to(total, base, o)]
            works["sums"] = bool(good)
            off = good[0] if good else off
        # What was paid against the total
        if payments:
            good = [(p, c) for p, c, due in payments if same(due, total)]
            works["payment"] = bool(good)
            paid, change = good[0] if good else (paid, change)

    amounts = {"subtotal": known["subtotal"][0] if known["subtotal"] else None, "discount": off or None,
               "service": service or None, "tax": tax or None, "rounding": rounding or None,
               "total": total, "paid": paid, "change": change or None}
    reasons = []
    if not total:
        reasons.append("No total")
    if strange:
        reasons.append("Unknown row: " + ", ".join(label for label, _ in strange))
    if works.get("products") is False:
        reasons.append("The products don't add up")
    if works.get("sums") is False and not strange:
        reasons.append("Subtotal, discount and tax don't lead to the total")
    if works.get("payment") is False:
        reasons.append("Paid minus change isn't the total")
    if total and not works:
        reasons.append("Nothing on the receipt confirms the total")
    return amounts, works, reasons
