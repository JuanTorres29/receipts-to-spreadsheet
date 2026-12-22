// The page repeats the rules in JavaScript. This compares them with check.py on every receipt.
// Run `python build.py` first: it leaves what Python decided in data/checked.json
import { readFileSync } from "node:fs";

const here = new URL(".", import.meta.url);
const check = new Function(readFileSync(new URL("check.js", here), "utf8") + "\nreturn check;")();
const receipts = JSON.parse(readFileSync(new URL("../data/checked.json", here), "utf8"));

let different = 0;
for (const { id, reading, amounts, works, reasons } of receipts) {
  const page = check(reading);
  const plain = (o) => JSON.stringify(Object.entries(o).sort());
  if (plain(page.amounts) !== plain(amounts) || plain(page.works) !== plain(works) || page.reasons.join() !== reasons.join()) {
    different += 1;
    console.log(id, "\n  python", amounts, works, reasons, "\n  page  ", page.amounts, page.works, page.reasons);
  }
}
console.log(`${receipts.length} readings compared, ${different} different`);
process.exit(different ? 1 : 0);
