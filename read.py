"""Step 1. Read every receipt photo with a vision model that runs on this computer.

Nothing is uploaded anywhere. Every photo gets one look. If its sums don't work, it gets a second
one, closer. Each look is a line in readings.jsonl, so the run can stop and continue later, and the
checks can be repeated without the model.

    python read.py              all the photos
    python read.py validation   only one part
"""
import base64
import io
import json
import sys
import time
import urllib.request
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image, ImageOps

from check import check

HERE = Path(__file__).parent
DATA = HERE / "data"
OUT = HERE / "readings.jsonl"
SOURCE = "https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/"
FILES = [
    "validation-00000-of-00001-cc3c5779fe22e8ca.parquet",
    "test-00000-of-00001-9c204eb3f4e11791.parquet",
    "train-00000-of-00004-b4aaeceff1d90ecb.parquet",
    "train-00001-of-00004-7dbbe248962764c5.parquet",
    "train-00002-of-00004-688fe1305a55e5cc.parquet",
    "train-00003-of-00004-2d0cd200555ed7fd.parquet",
]
MODEL = "qwen3.5:9b"
SERVER = "http://127.0.0.1:11434/api/chat"
LOOKS = (1280, 1920)  # long side of the photo, in pixels, in the first look and in the second

TEXT = {"type": "string"}


def rows_of(*fields):
    return {"type": "array", "items": {"type": "object", "properties": {k: TEXT for k in fields}, "required": list(fields)}}


SCHEMA = {
    "type": "object",
    "properties": {
        "products": rows_of("quantity", "name", "unit_price", "amount"),
        "rows": rows_of("label", "amount"),
    },
    "required": ["products", "rows"],
}
# The model copies and never decides: which row is a tax, a discount or the total is settled later, in check.py
PROMPT = (
    "Copy this receipt into JSON, exactly as printed, with the dots and commas of every number. "
    "Never calculate, correct or guess. Use an empty string for anything that is not printed. "
    "products: one per product line. quantity is the count printed before or after the name, such as 1, 2x or 1.00; "
    "amount is the line's total at the right. "
    "rows: every line below the products that has an amount, in order, such as subtotal, discount, service, tax, "
    "rounding, total, payments and change. label is the printed text and amount the printed number."
)


def receipts(only=None):
    """Yields (id, photo, labels) for every receipt of the public dataset."""
    DATA.mkdir(exist_ok=True)
    count = {}
    for name in FILES:
        part = name.split("-")[0]
        if only and part != only:
            continue
        path = DATA / name
        if not path.exists():
            print("downloading", name, flush=True)
            half = path.with_suffix(".part")
            urllib.request.urlretrieve(SOURCE + name, half)
            half.rename(path)
        table = pq.read_table(path)
        for row in range(table.num_rows):
            n = count.get(part, 0)
            count[part] = n + 1
            yield f"{part}-{n:03d}", table["image"][row], table["ground_truth"][row]


def open_photo(cell, side):
    photo = ImageOps.exif_transpose(Image.open(io.BytesIO(cell.as_py()["bytes"]))).convert("RGB")
    scale = side / max(photo.size)
    if scale > 1:
        return photo.resize((round(photo.width * scale), round(photo.height * scale)), Image.LANCZOS)
    photo.thumbnail((side, side))
    return photo


def ask(photo):
    jpeg = io.BytesIO()
    photo.save(jpeg, "JPEG", quality=92)
    body = {
        "model": MODEL,
        "stream": False,
        "think": False,
        "format": SCHEMA,
        "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 3000},
        "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(jpeg.getvalue()).decode()]}],
    }
    request = urllib.request.Request(SERVER, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=900) as answer:
        return json.load(answer)["message"]["content"]


def main():
    part = sys.argv[1] if len(sys.argv) > 1 else None
    entries = [json.loads(line) for line in OUT.read_text(encoding="utf-8").splitlines()] if OUT.exists() else []
    first = {e["id"]: e["reading"] for e in entries if e["look"] == 1}
    done = {(e["id"], e["look"]) for e in entries}
    with OUT.open("a", encoding="utf-8", newline="\n") as out:
        for look, side in enumerate(LOOKS, 1):
            for key, image, _ in receipts(part):
                if (key, look) in done or (look == 2 and not check(first[key])[2]):
                    continue
                start = time.time()
                answer = ask(open_photo(image, side))
                try:
                    reading = json.loads(answer)
                except json.JSONDecodeError:
                    reading = None  # an answer that isn't complete counts as not read, never as a guess
                if look == 1:
                    first[key] = reading
                entry = {"id": key, "look": look, "seconds": round(time.time() - start, 1), "reading": reading}
                out.write(json.dumps(entry, ensure_ascii=False) + "\n")
                out.flush()
                print(key, "look", look, entry["seconds"], "s", flush=True)


if __name__ == "__main__":
    main()
