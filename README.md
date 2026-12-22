# 1,000 photos of receipts, one sheet that adds up

A thousand real receipts, photographed by hand: crumpled, faded, half in the shade. This project reads them and fills a spreadsheet. A receipt goes in only if its own sums work. The rest waits for a person, with the reason written down.

**[Open the page and find the wrong number](https://juantorres29.github.io/receipts-to-spreadsheet/page/)**

![The page](page.png)

## Where each photo went

| Place | Photos | Total |
|---|---:|---:|
| In the sheet | 788 | Rp 96,184,552 |
| For a person | 132 | Rp 18,135,098 |
| Already in: the same photo, saved again | 80 | Rp 6,576,681 |

The three add up to the 1,000 that came in. If a photo is lost or counted twice, the program stops.

## Reading and deciding are kept apart

A vision model copies what is printed, and that is all it does. The decisions are in [`check.py`](check.py), and they are sums anyone can repeat:

- the products add up to the subtotal, or to the total,
- subtotal, discount, service and tax lead to the total,
- what was paid minus the change is the total.

If one of them fails, the photo gets a second look, closer. If it fails again, or a row has a name nobody has explained, the receipt waits for a person.

## Does it work?

The rules were written looking at 100 photos and then frozen. These are the other 900, without the repeats:

| What is done | Right | With an error | For a person |
|---|---:|---:|---:|
| Everything goes in | 680 | 142 | 0 |
| Only what adds up | 619 | 26 | 177 |
| A second look at the rest | 628 | 28 | 166 |
| **12 labels explained, once** | **663** | **30** | **129** |

An error is an amount that isn't the one in the photo, or one that is printed and got left out. Of the last 30, 10 have a wrong amount: six are off by less than 100 rupiah, two take a voucher for a discount, and in two a pair of prices was misread and the mistakes cancel out. The other 20 left something out, usually the subtotal.

The last row is a person's part. Some tills print "CG" for the change or "DU" for the total. Someone says once what each label means, in [`words.csv`](words.csv), and every receipt that has it goes through. "OTHERS" means two things, so the file also says which row comes before it. The labels come from these same photos: that row shows the work it saves, not how the rules would do on new ones.

Of the 129 that wait, 61 had nothing wrong. Most of those, 44, wait because they could be the same receipt as another photo. The date and the receipt number would tell them apart, but here both are blurred.

An amount that matches what people wrote down for that receipt counts as right. When it doesn't, the photo decides. Those 331 cases are in [`photo-check.csv`](photo-check.csv), each with what is printed. In 118 of them the reading was right, and the public label was wrong or didn't have that amount.

## What the sums can't see

- **Names and quantities.** 1,333 of 1,494 product names came out letter by letter, and 1,368 of 1,375 quantities. If names matter, they are matched with the shop's own list of products.
- **A row that is left out** when the rest still adds up.
- **Two mistakes that cancel out.** One receipt has 3,000 and 97,000 where the photo says 1,000 and 99,000.
- **A difference smaller than the rounding.** Cash totals are rounded to 100 rupiah, so the sums let 99 pass. That is less than one US cent.
- **Dates and shops.** Whoever published the photos blurred them, so the sheet doesn't have them. With your own receipts, they are the first two columns.

## Repeats

80 photos are another one saved again. Only 2 of those files are identical, so they are found by comparing what the photos show. When two different photos have the same products, total and payment, a person decides: without the date, they could be the same receipt or two equal purchases.

## Run it

It needs [Ollama](https://ollama.com) and a graphics card with 8 GB. The photos never leave the computer.

```bash
pip install -r requirements.txt
ollama pull qwen3.5:9b
python read.py       # downloads the photos (2.3 GB) and reads them, about 6 seconds each on an RTX 5060
python build.py      # checks, spreadsheet and page, in under a minute
node page/test-check.mjs   # the page and check.py must give the same answer on every receipt
```

`readings.jsonl` already has every reading, so `build.py` also works without the model.

| File | What it is |
|---|---|
| `read.py` | Copies each photo into products and rows |
| `check.py` | The sums, and what each printed label means |
| `build.py` | Repeats, spreadsheet, measures and page |
| `words.csv` | What a person answered about the labels the rules don't know |
| `photo-check.csv` | Every amount that didn't match the public labels, and what the photo says |
| `receipts.xlsx` | The result: receipts, products, the ones that wait and the repeats |
| `page/index.html` | The page. Change any number and the sums answer |

## Data

[CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2), by NAVER CLOVA ([repository](https://github.com/clovaai/cord)), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). S. Park and others, *CORD: A Consolidated Receipt Dataset for Post-OCR Parsing*, 2019. The photos on the page are cropped and resized. Shop names and addresses were already blurred.

Font: IBM Plex Sans, SIL Open Font License 1.1.

[Juan Torres](https://github.com/JuanTorres29)
