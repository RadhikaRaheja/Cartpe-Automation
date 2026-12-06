"""Collect products from CartPe storefronts into data/products.json.

CartPe stores render in the browser, so a headless browser is used. Products are
detected from the rendered page: a link that holds a product image, near a price.
If a store returns nothing, a screenshot and the page HTML are saved in debug/
so the selectors can be adjusted.

Usage:  python scripts/scrape.py [--debug] [--only store-id]
"""
import argparse, datetime, hashlib, json, pathlib, re, sys, time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
STORES = ROOT / "stores.json"
OUT = ROOT / "data" / "products.json"
DEBUG = ROOT / "debug"

EXTRACT_JS = r"""
(requirePrice) => {
  const PRICE = /(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)/gi;
  const hasPrice = el => /(?:₹|Rs\.?|INR)\s*\d/i.test(el.innerText || "");
  const found = new Map();
  for (const a of document.querySelectorAll("a[href]")) {
    const img = a.querySelector("img");
    if (!img) continue;
    let u; try { u = new URL(a.href); } catch { continue; }
    if (u.origin !== location.origin || u.pathname === "/" || u.pathname === "") continue;
    const key = u.pathname + u.search;
    if (found.has(key)) continue;

    // climb to the smallest container that holds this product's text, without reaching other products
    let card = a;
    for (let i = 0; i < 5 && card.parentElement; i++) {
      if (hasPrice(card)) break;
      const parent = card.parentElement;
      const hrefs = new Set([...parent.querySelectorAll("a[href] img")].map(x => x.closest("a").href));
      if (hrefs.size > 1) break;
      card = parent;
    }
    const text = (card.innerText || "").trim();
    const prices = [...text.matchAll(PRICE)].map(m => parseFloat(m[1].replace(/,/g, ""))).filter(n => n > 0);
    if (requirePrice && !prices.length) continue;

    const lines = text.split("\n").map(s => s.trim()).filter(Boolean)
      .filter(s => !/(?:₹|Rs\.?|INR)\s*\d/i.test(s) && !/^\d+%?\s*off$/i.test(s) && !/add to cart|buy now|sold out|out of stock|wishlist/i.test(s));
    let title = (img.alt || "").trim();
    if (!title || title.length < 3 || /^(image|product|photo)/i.test(title)) title = lines.sort((x, y) => y.length - x.length)[0] || "";
    const src = img.currentSrc || img.src || img.getAttribute("data-src") || "";
    found.set(key, {
      url: a.href,
      title: title.slice(0, 200),
      image: src.startsWith("data:") ? "" : src,
      price: prices.length ? Math.min(...prices) : null,
      mrp: prices.length > 1 ? Math.max(...prices) : null,
    });
  }
  return [...found.values()];
}
"""

def slug_name(url):
    return urlparse(url).hostname.split(".")[0].replace("-", " ").title()

def pid(store_id, url):
    p = urlparse(url)
    return f"{store_id}-" + hashlib.sha1((p.path + "?" + p.query).encode()).hexdigest()[:10]

def load_more(page):
    last = 0
    for _ in range(30):
        page.mouse.wheel(0, 6000)
        page.wait_for_timeout(700)
        for btn in page.get_by_role("button", name=re.compile(r"load more|show more|view more", re.I)).all():
            try:
                if btn.is_visible():
                    btn.click(timeout=1500)
                    page.wait_for_timeout(900)
            except Exception:
                pass
        h = page.evaluate("document.body.scrollHeight")
        if h == last:
            break
        last = h

def scrape_store(browser, store, debug):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-IN")
    page = ctx.new_page()
    try:
        page.goto(store["url"], wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)
        load_more(page)
        items = page.evaluate(EXTRACT_JS, True)
        if not items:
            items = page.evaluate(EXTRACT_JS, False)
            items = [i for i in items if urlparse(i["url"]).path.count("/") >= 2]
        if debug or not items:
            d = DEBUG / store["id"]
            d.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(d / "page.png"), full_page=True)
            (d / "page.html").write_text(page.content(), encoding="utf-8")
        return items
    finally:
        ctx.close()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args()

    stores = json.loads(STORES.read_text(encoding="utf-8"))
    if args.only:
        stores = [s for s in stores if s["id"] == args.only]
    old = {p["id"]: p for p in json.loads(OUT.read_text(encoding="utf-8") or "[]")}
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    ok_stores = set()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for s in stores:
            s.setdefault("name", slug_name(s["url"]))
            try:
                items = scrape_store(browser, s, args.debug)
            except Exception as e:
                print(f"[{s['id']}] FAILED: {e}", file=sys.stderr)
                continue
            print(f"[{s['id']}] {len(items)} products")
            if not items:
                continue
            ok_stores.add(s["id"])
            seen = set()
            for it in items:
                i = pid(s["id"], it["url"])
                seen.add(i)
                prev = old.get(i, {})
                old[i] = {
                    "id": i, "store": s["id"], "storeName": s["name"],
                    "title": it["title"] or prev.get("title", ""),
                    "price": it["price"], "mrp": it["mrp"],
                    "image": it["image"] or prev.get("image", ""),
                    "url": it["url"],
                    "addedAt": prev.get("addedAt", now),
                    "gone": False,
                }
            for i, p in old.items():
                if p["store"] == s["id"] and i not in seen:
                    p["gone"] = True
            time.sleep(2)  # be polite between stores
        browser.close()

    products = sorted(old.values(), key=lambda p: p["addedAt"], reverse=True)
    OUT.write_text(json.dumps(products, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(products)} products from {len(ok_stores)}/{len(stores)} stores")

if __name__ == "__main__":
    main()
