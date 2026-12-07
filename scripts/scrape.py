"""Collect products from CartPe storefronts into data/products.json.

CartPe storefronts draw their product cards with JavaScript and the cards have no
normal links. Each card does have a "Copy Product URL" button, so the scraper:
  1. opens the store in a headless browser and loads the full list,
  2. reads title, price, MRP and image from every product card,
  3. clicks each NEW card's copy button and captures the link it copies.

Usage:  python scripts/scrape.py [--debug] [--only store-id] [--max 300]
"""
import argparse, datetime, hashlib, json, pathlib, sys, time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
STORES = ROOT / "stores.json"
OUT = ROOT / "data" / "products.json"
DEBUG = ROOT / "debug"

# Capture whatever the page copies to the clipboard.
INIT_JS = """
window.__copied = [];
try {
  const orig = navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText.bind(navigator.clipboard) : null;
  if (navigator.clipboard) {
    navigator.clipboard.writeText = (t) => { window.__copied.push(String(t)); return orig ? orig(t).catch(() => {}) : Promise.resolve(); };
  }
  const execOrig = document.execCommand.bind(document);
  document.addEventListener('copy', () => {
    const s = String(document.getSelection ? document.getSelection() : '');
    if (s) window.__copied.push(s);
  }, true);
} catch (e) {}
"""

CARDS_JS = r"""
() => {
  const num = s => { const m = (s || "").replace(/,/g, "").match(/(\d+(?:\.\d+)?)/); return m ? parseFloat(m[1]) : null; };
  return [...document.querySelectorAll(".product-card")].map((card, index) => {
    const title = (card.querySelector("h3, h2, h4")?.innerText || "").trim();
    const ps = [...card.querySelectorAll("p")].map(p => ({ txt: p.innerText, strike: p.classList.contains("line-through") || getComputedStyle(p).textDecorationLine.includes("line-through") }));
    const price = num(ps.find(p => !p.strike && /\d/.test(p.txt))?.txt);
    const mrp = num(ps.find(p => p.strike)?.txt);
    const img = card.querySelector("img");
    const image = img ? (img.currentSrc || img.src || img.getAttribute("data-src") || "") : "";
    return { index, title, price, mrp, image: image.startsWith("data:") ? "" : image };
  });
}
"""

def slug_name(url):
    return urlparse(url).hostname.split(".")[0].replace("-", " ").title()

def pid(store_id, c):
    key = urlparse(c["image"]).path if c["image"] else f'{c["title"]}|{c["price"]}'
    return f"{store_id}-" + hashlib.sha1(key.encode()).hexdigest()[:10]

def card_count(page):
    return page.locator(".product-card").count()

def load_all(page, limit):
    """Scroll and press any 'load more' button until the card count stops growing."""
    stable = 0
    last = card_count(page)
    for _ in range(80):
        page.mouse.wheel(0, 8000)
        page.wait_for_timeout(900)
        for name in ("load more", "show more", "view more"):
            for btn in page.get_by_role("button", name=name, exact=False).all():
                try:
                    if btn.is_visible():
                        btn.scroll_into_view_if_needed(timeout=1500)
                        btn.click(timeout=2000)
                        page.wait_for_timeout(1500)
                except Exception:
                    pass
        n = card_count(page)
        stable = stable + 1 if n == last else 0
        last = n
        if n >= limit or stable >= 3:
            break
    return last

def copy_link(page, index, store_url):
    """Click one card's copy button and return the link it copied (or '')."""
    card = page.locator(".product-card").nth(index)
    btn = card.locator('button[title="Copy Product URL"]')
    if not btn.count():
        return ""
    page.evaluate("window.__copied = []")
    btn.first.scroll_into_view_if_needed(timeout=3000)
    btn.first.click(timeout=3000)
    page.wait_for_timeout(250)
    copied = page.evaluate("window.__copied")
    if not copied:
        try:
            copied = [page.evaluate("navigator.clipboard.readText()")]
        except Exception:
            copied = []
    link = (copied[-1] if copied else "").strip()
    if link.startswith("/"):
        link = store_url.rstrip("/") + link
    return link if link.startswith("http") else ""

def scrape_store(browser, store, known, limit, debug):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-IN")
    try:
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=store["url"].rstrip("/"))
    except Exception:
        pass
    ctx.add_init_script(INIT_JS)
    page = ctx.new_page()
    try:
        page.goto(store["url"], wait_until="networkidle", timeout=60000)
        try:
            page.wait_for_selector(".product-card", timeout=20000)
        except Exception:
            pass
        load_all(page, limit)
        cards = page.evaluate(CARDS_JS)
        if debug or not cards:
            d = DEBUG / store["id"]
            d.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(d / "page.png"), full_page=True)
            (d / "page.html").write_text(page.content(), encoding="utf-8")

        items, seen = [], set()
        link_ok = True
        for c in cards[:limit]:
            i = pid(store["id"], c)
            if i in seen:
                continue
            seen.add(i)
            url = known.get(i, {}).get("url", "")
            # Only resolve links for products we have not seen before.
            if (not url or url.rstrip("/") == store["url"].rstrip("/")) and link_ok:
                try:
                    url = copy_link(page, c["index"], store["url"])
                    if page.url.rstrip("/") != store["url"].rstrip("/") and "/product" in page.url:
                        # the click navigated instead of copying: stop trying
                        link_ok = False
                        url = page.url
                        page.go_back()
                        page.wait_for_timeout(1500)
                        load_all(page, limit)
                except Exception as e:
                    print(f"  link failed for '{c['title'][:30]}': {e}", file=sys.stderr)
            items.append({**c, "id": i, "url": url or store["url"]})
        return items
    finally:
        ctx.close()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--max", type=int, default=300, help="max products per store")
    args = ap.parse_args()

    stores = json.loads(STORES.read_text(encoding="utf-8"))
    if args.only:
        stores = [s for s in stores if s["id"] == args.only]
    raw = OUT.read_text(encoding="utf-8").strip() if OUT.exists() else ""
    old = {p["id"]: p for p in (json.loads(raw) if raw else [])}
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    ok_stores = set()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for s in stores:
            s.setdefault("name", slug_name(s["url"]))
            known = {k: v for k, v in old.items() if v["store"] == s["id"]}
            try:
                items = scrape_store(browser, s, known, args.max, args.debug)
            except Exception as e:
                print(f"[{s['id']}] FAILED: {e}", file=sys.stderr)
                continue
            with_link = sum(1 for it in items if it["url"].rstrip("/") != s["url"].rstrip("/"))
            print(f"[{s['id']}] {len(items)} products, {with_link} with product links")
            if not items:
                continue
            ok_stores.add(s["id"])
            seen = set()
            for it in items:
                seen.add(it["id"])
                prev = old.get(it["id"], {})
                old[it["id"]] = {
                    "id": it["id"], "store": s["id"], "storeName": s["name"],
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
            time.sleep(2)
        browser.close()

    products = sorted(old.values(), key=lambda p: p["addedAt"], reverse=True)
    OUT.write_text(json.dumps(products, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(products)} products from {len(ok_stores)}/{len(stores)} stores")

if __name__ == "__main__":
    main()
