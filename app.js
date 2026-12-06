(() => {
  const LS = { posted: "cpq.posted", manual: "cpq.manual", tpl: "cpq.template" };
  const DEFAULT_TPL = "🛍️ {title}\n💰 ₹{price}\n🔗 {url}";
  const $ = id => document.getElementById(id);
  const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
  const write = (k, v) => localStorage.setItem(k, JSON.stringify(v));

  const S = {
    products: [], posted: read(LS.posted, {}), manual: read(LS.manual, []),
    tpl: read(LS.tpl, DEFAULT_TPL), status: "pending", store: "all", q: "", current: null,
  };

  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = n => n == null ? "" : Number(n).toLocaleString("en-IN");
  const toast = msg => { const t = $("toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("show"), 1800); };
  const fmtDate = iso => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

  async function load() {
    let scraped = [];
    try { scraped = await (await fetch("data/products.json?" + Date.now())).json(); } catch { /* offline or empty */ }
    S.products = [...S.manual, ...scraped.filter(p => !p.gone)];
    render();
  }

  const visible = () => S.products.filter(p => {
    const done = !!S.posted[p.id];
    if (S.status === "pending" && done) return false;
    if (S.status === "posted" && !done) return false;
    if (S.store !== "all" && p.store !== S.store) return false;
    if (S.q && !(p.title || "").toLowerCase().includes(S.q)) return false;
    return true;
  });

  function render() {
    const total = S.products.length;
    const done = S.products.filter(p => S.posted[p.id]).length;
    $("leftCount").textContent = total - done;
    $("subline").textContent = total ? `${done} of ${total} posted` : "No products yet";
    $("barFill").style.width = total ? (done / total * 100) + "%" : "0";
    $("barFill").parentElement.setAttribute("aria-valuenow", total ? Math.round(done / total * 100) : 0);

    // store chips with pending counts
    const stores = new Map();
    S.products.forEach(p => {
      const s = stores.get(p.store) || { name: p.storeName || p.store, left: 0 };
      if (!S.posted[p.id]) s.left++;
      stores.set(p.store, s);
    });
    $("chips").innerHTML = `<button class="chip ${S.store === "all" ? "on" : ""}" data-st="all">All stores</button>` +
      [...stores].map(([id, s]) => `<button class="chip ${S.store === id ? "on" : ""}" data-st="${esc(id)}">${esc(s.name)}<b>${s.left}</b></button>`).join("");

    const list = visible();
    $("grid").innerHTML = list.map(p => {
      const d = S.posted[p.id];
      return `<article class="card ${d ? "posted" : ""}">
        <img loading="lazy" referrerpolicy="no-referrer" src="${esc(p.image)}" alt="" onerror="this.removeAttribute('src')">
        <div class="meta">
          <span class="store">${esc(p.storeName || p.store)}</span>
          <span class="title">${esc(p.title || "Untitled product")}</span>
          <span class="price">${p.price != null ? "₹" + money(p.price) : ""}${p.mrp ? `<s>₹${money(p.mrp)}</s>` : ""}</span>
          ${d ? `<span class="stamp">Posted ${fmtDate(d)}</span>` : ""}
        </div>
        <div class="acts">
          <button class="btn small ${d ? "" : "primary"}" data-act="open" data-id="${esc(p.id)}">${d ? "Post again" : "Post"}</button>
          <button class="btn small" data-act="toggle" data-id="${esc(p.id)}">${d ? "Undo" : "Mark posted"}</button>
        </div></article>`;
    }).join("");

    const empty = $("empty");
    empty.hidden = list.length > 0;
    if (!list.length) {
      empty.textContent = !total
        ? "Nothing here yet. Run the “Refresh products” action on GitHub, or add links by hand in Settings."
        : S.status === "pending" ? "All caught up. Nothing left to post in this view." : "Nothing matches this view.";
    }
  }

  const fill = (tpl, p) => {
    const v = { title: p.title, price: p.price != null ? money(p.price) : "", mrp: p.mrp ? money(p.mrp) : "", store: p.storeName || "", url: p.url };
    return tpl.split("\n").map(line => {
      const keys = [...line.matchAll(/\{(\w+)\}/g)].map(m => m[1]);
      if (keys.some(k => !v[k])) return null;
      return line.replace(/\{(\w+)\}/g, (_, k) => v[k] ?? "");
    }).filter(l => l !== null).join("\n");
  };

  function openPost(p) {
    S.current = p;
    $("pdTitle").textContent = p.title || "Product";
    $("pdImg").src = p.image || "";
    $("pdImg").referrerPolicy = "no-referrer";
    $("pdMsg").value = fill(S.tpl, p);
    syncWa();
    if (!$("postDlg").open) $("postDlg").showModal();
  }
  const syncWa = () => { $("pdWa").href = "https://wa.me/?text=" + encodeURIComponent($("pdMsg").value); };

  function mark(id, on) {
    if (on) S.posted[id] = new Date().toISOString(); else delete S.posted[id];
    write(LS.posted, S.posted);
    render();
  }
  const nextPending = exceptId => visible().filter(p => !S.posted[p.id] && p.id !== exceptId)[0];

  // events
  $("grid").addEventListener("click", e => {
    const b = e.target.closest("button[data-act]"); if (!b) return;
    const p = S.products.find(x => x.id === b.dataset.id); if (!p) return;
    if (b.dataset.act === "open") openPost(p); else mark(p.id, !S.posted[p.id]);
  });
  $("chips").addEventListener("click", e => { const c = e.target.closest(".chip"); if (c) { S.store = c.dataset.st; render(); } });
  $("statusSeg").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    S.status = b.dataset.s;
    document.querySelectorAll("#statusSeg button").forEach(x => x.classList.toggle("on", x === b));
    render();
  });
  $("q").addEventListener("input", e => { S.q = e.target.value.trim().toLowerCase(); render(); });
  $("nextBtn").addEventListener("click", () => { const p = nextPending(); p ? openPost(p) : toast("Nothing pending in this view"); });
  $("pdMsg").addEventListener("input", syncWa);
  $("pdCopy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($("pdMsg").value); toast("Message copied"); }
    catch { $("pdMsg").select(); document.execCommand("copy"); toast("Message copied"); }
  });
  $("pdDone").addEventListener("click", () => { mark(S.current.id, true); $("postDlg").close(); toast("Marked as posted"); });
  $("pdDoneNext").addEventListener("click", () => {
    const id = S.current.id; mark(id, true);
    const n = nextPending(id);
    if (n) openPost(n); else { $("postDlg").close(); toast("That was the last one"); }
  });

  // settings
  $("settingsBtn").addEventListener("click", () => { $("tpl").value = S.tpl; $("setDlg").showModal(); });
  $("tplSave").addEventListener("click", () => { S.tpl = $("tpl").value || DEFAULT_TPL; write(LS.tpl, S.tpl); toast("Template saved"); });
  $("manualAdd").addEventListener("click", () => {
    const urls = $("manual").value.split(/\s+/).filter(u => /^https?:\/\//i.test(u));
    let added = 0;
    urls.forEach(u => {
      const id = "manual-" + btoa(unescape(encodeURIComponent(u))).replace(/[^a-z0-9]/gi, "").slice(-14);
      if (S.manual.some(m => m.id === id)) return;
      const host = new URL(u).hostname.split(".")[0];
      const last = decodeURIComponent(new URL(u).pathname.split("/").filter(Boolean).pop() || host).replace(/[-_]+/g, " ");
      S.manual.unshift({ id, store: host, storeName: host, title: last, url: u, image: "", price: null, mrp: null, addedAt: new Date().toISOString() });
      added++;
    });
    write(LS.manual, S.manual); $("manual").value = ""; toast(added + " added"); load();
  });
  $("exp").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify({ posted: S.posted, manual: S.manual, tpl: S.tpl }, null, 1)], { type: "application/json" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: "post-progress.json" });
    a.click(); URL.revokeObjectURL(a.href);
  });
  $("imp").addEventListener("change", async e => {
    try {
      const d = JSON.parse(await e.target.files[0].text());
      S.posted = { ...S.posted, ...(d.posted || {}) };
      S.manual = d.manual?.length ? d.manual : S.manual;
      S.tpl = d.tpl || S.tpl;
      write(LS.posted, S.posted); write(LS.manual, S.manual); write(LS.tpl, S.tpl);
      toast("Progress imported"); load();
    } catch { toast("That file could not be read"); }
  });
  $("reset").addEventListener("click", () => {
    if (!confirm("Clear all posted marks and manual links in this browser?")) return;
    S.posted = {}; S.manual = []; write(LS.posted, {}); write(LS.manual, []); load(); $("setDlg").close();
  });

  load();
})();
