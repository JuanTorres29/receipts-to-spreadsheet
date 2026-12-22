// The same rules as check.py, so the page can answer when a number is changed.
// `node page/test-check.mjs` compares both on every receipt.
const ROUNDING = 99;
const KINDS = [
  ["count", /item|qty|jumlah|pcs|pax|\bqt\b/],
  ["change", /chang|kembali|kmbl/],
  ["rounding", /round|bulat/],
  ["subtotal", /sub|^net|before tax|dpp/],
  ["service", /\bser?v|\bsv?c|srv/],
  ["discount", /dis[ck]|promo|voucher|member|club|hemat|potongan/],
  ["tax", /total tax/],
  ["total", /t\s*o\s*t\s*a\s*l|^tl$|amount due/],
  ["tax", /tax|pb\s*[1il]|ppn|pajak|p\W*rest|\bvat\b/],
  ["paid", /cash|tunai|bayar|tender|paid|card|kartu|visa|master|debi|[ck]redi|edc|bca|mandiri|bni|\bbri\b|cimb|ovo|go-?\s?pay|dana\b|linkaja|flazz|gift|e-?money|payment/],
];

function money(text) {
  text = String(text ?? "");
  const found = text.match(/\d{1,3}(?: \d{3})+(?![\d.,%])|\d[\d.,]*(?!\d|[.,]|\s*%)/g);
  if (!found) return null;
  const digits = found.reduce((a, b) => (b.length > a.length ? b : a)).replaceAll(" ", "");
  const cents = digits.match(/[.,](\d{1,2})$/);
  let value = parseInt((cents ? digits.slice(0, cents.index) : digits).replace(/[.,]/g, "") || "0", 10);
  if (cents) value += Number(cents[1]) / 10 ** cents[1].length;
  return /-\s*(?:rp)?[.\s]*\d|\d\s*-\s*$|\(\s*(?:rp)?[.\s]*\d|\d\s*\)\s*$/i.test(text) ? -value : value;
}

const same = (a, b) => Math.abs(a - b) <= ROUNDING;
const add = (list) => list.reduce((a, b) => a + b, 0);
const ways = (list) => { const all = list.map(Math.abs); return [...new Set([add(all), ...all])]; };
const taxIsInside = (tax, total) => [0.1, 0.11].some((rate) => same(tax, (total * rate) / (1 + rate)));

function understand(rows) {
  const known = { subtotal: [], discount: [], service: [], tax: [], rounding: [], total: [], paid: [], change: [] };
  const strange = [], kinds = [];
  for (const row of rows) {
    const label = row.label.trim().replace(/\s+/g, " ");
    let amount = money(row.amount);
    if (amount === null) {
      const glued = label.match(/[a-z].*?\s(\d{1,3}(?:[.,]\d{3})+)$/i);
      amount = glued ? money(glued[1]) : null;
    }
    let kind = row.kind ?? KINDS.find(([, pattern]) => pattern.test(label.toLowerCase()))?.[0] ?? null; // row.kind: a person explained it
    kinds.push(kind);
    if (!amount || kind === "group") continue;
    if (kind === "count") {
      if (amount < 1000) continue;
      kind = "subtotal";
    }
    if (amount < 0 && (kind === null || kind === "paid") && !known.total.length) kind = "discount";
    if (kind === null && known.total.length) kind = "paid";
    if (kind) known[kind].push(amount);
    else strange.push([label || "a row without a name", amount]);
    kinds[kinds.length - 1] = kind ?? "strange";
  }
  known.subtotal.push(...known.total.slice(0, -1));
  known.total = known.total.slice(-1);
  return { known, strange, kinds };
}

function check(reading) {
  if (!reading) return { amounts: {}, works: {}, how: {}, kinds: [], net: 0, reasons: ["The photo could not be read"] };
  const products = reading.products.map((p) => money(p.amount)).filter((x) => x !== null);
  const net = add(products);
  let { known, strange, kinds } = understand(reading.rows);
  const [service, tax, rounding] = ["service", "tax", "rounding"].map((k) => add(known[k]));
  const extras = service + tax + rounding;
  const offs = ways(known.discount);
  const payments = [];
  for (const paid of ways(known.paid)) for (const change of ways(known.change)) if (paid) payments.push([paid, change, paid - change]);

  const leadsTo = (total, base, off) =>
    same(base - off + extras, total) ? "added"
    : tax && same(base - off + service + rounding, total) && taxIsInside(tax, total) ? "tax inside"
    : off && same(base + extras, total) && (same(net, base) || same(net - off, base)) ? "discount inside" : null;

  let total = known.total.length ? known.total[0] : null;
  const bases = known.subtotal.length ? known.subtotal : [net];
  if (!total) {
    total = null;
    search: for (const [, , due] of payments) for (const base of bases) for (const off of offs)
      if (due > 0 && leadsTo(due, base, off)) { total = due; break search; }
  }
  strange = strange.filter(([, amount]) => ![total ?? 0, ...bases].some((x) => same(amount, x)));

  const works = {}, how = {};
  let off = offs[0];
  let [paid, change] = payments.length ? payments[0] : [null, add(known.change.map(Math.abs))];
  if (total) {
    if (products.length) {
      const goals = offs.flatMap((o) => known.subtotal.flatMap((sub) => [[sub, "subtotal"], [sub + o, "subtotal before the discount"], [sub - o, "subtotal after the discount"]]));
      goals.push(...offs.flatMap((o) => [[total, "total"], [total - extras, "total before tax and service"], [total + o, "total before the discount"], [total + o - extras, "total before the discount, tax and service"]]));
      how.products = goals.find(([goal]) => same(net, goal)) ?? null;
      works.products = how.products !== null;
      how.products ??= goals[0];
    }
    if (known.subtotal.length || extras || off) {
      const good = bases.flatMap((base) => offs.map((o) => ({ base, off: o, way: leadsTo(total, base, o) }))).filter((x) => x.way);
      works.sums = good.length > 0;
      if (good.length) off = good[0].off;
      how.sums = good[0] ?? { base: bases[0], off, way: "added" };
    }
    if (payments.length) {
      const good = payments.filter(([, , due]) => same(due, total));
      works.payment = good.length > 0;
      if (good.length) [paid, change] = good[0];
    }
  }
  const amounts = {
    subtotal: known.subtotal[0] ?? null, discount: off || null, service: service || null, tax: tax || null,
    rounding: rounding || null, total, paid, change: change || null,
  };
  const reasons = [];
  if (!total) reasons.push("No total");
  if (strange.length) reasons.push("Unknown row: " + strange.map(([label]) => label).join(", "));
  if (works.products === false) reasons.push("The products don't add up");
  if (works.sums === false && !strange.length) reasons.push("Subtotal, discount and tax don't lead to the total");
  if (works.payment === false) reasons.push("Paid minus change isn't the total");
  if (total && !Object.keys(works).length) reasons.push("Nothing on the receipt confirms the total");
  return { amounts, works, reasons, net, kinds, how };
}
