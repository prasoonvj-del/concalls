/* Market Desk - news brief + concall summaries. Plain JS, no dependencies. */
(function () {
  "use strict";
  const IDX = window.DESK_INDEX || { briefs: [], updated: "" };
  const $ = (s, el) => (el || document).querySelector(s);
  const view = $("#view");
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const cssv = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage unavailable */ } },
  };
  const theme = store.get("theme", "auto");
  if (theme !== "auto") document.documentElement.dataset.theme = theme;
  // look: Modern (rounded, soft, animated) or Classic - one tap in the header, also in Settings
  const setLook = (l) => {
    document.documentElement.dataset.look = l; store.set("look", l);
    const b = document.getElementById("lookbtn"); if (b) b.textContent = l === "modern" ? "✦ Modern" : "◻ Classic";
  };
  setLook(store.get("look", "modern"));
  const lookBtn = document.getElementById("lookbtn");
  if (lookBtn) lookBtn.onclick = () => setLook(document.documentElement.dataset.look === "modern" ? "classic" : "modern");

  /* ------------------------------------------------------------ data */
  // a file that never arrives (a stalled connection, a VPN) must not leave the page on "Loading..." for ever
  function loadScript(src, ms = 45000) {
    return new Promise((res, rej) => {
      const s = document.createElement("script");
      const t = setTimeout(() => { s.remove(); rej(new Error("Timed out loading " + src)); }, ms);
      s.src = src; s.onload = () => { clearTimeout(t); res(); }; s.onerror = () => { clearTimeout(t); rej(new Error("Couldn't load " + src)); };
      document.head.appendChild(s);
    });
  }
  // links are stored short ("g:<token>" for Google News); expand once after loading
  const expandLinks = (stories) => (stories || []).forEach((st) => (st.sources || []).forEach((x) => {
    if (x.link && x.link.startsWith("g:")) x.link = "https://news.google.com/rss/articles/" + x.link.slice(2) + "?oc=5";
  }));
  async function getBrief(date) {
    window.DESK_BRIEFS = window.DESK_BRIEFS || {};
    if (!window.DESK_BRIEFS[date]) await loadScript("data/brief-" + date + ".js");
    const b = window.DESK_BRIEFS[date];
    if (b && !b._x) { expandLinks(b.stories); b._x = 1; }
    return b;
  }
  // Tech / Auto / Sports stories live in their own file, fetched the first time a tab (or one of its stories) is opened
  async function withTabs(b) {
    if (!b || b.tabs) return b;
    window.DESK_TABS = window.DESK_TABS || {};
    const date = b.date;
    if (!window.DESK_TABS[date]) { try { await loadScript("data/tabs-" + date + ".js"); } catch (e) { window.DESK_TABS[date] = []; } }
    b.tabs = window.DESK_TABS[date] || [];
    b.tabs.forEach((t) => expandLinks(t.stories));
    return b;
  }
  const CCV = "";
  const BUILD = "";
  // a summary is only shown if it belongs to the company asked for
  async function ccHtml(c) {
    window.DESK_CCH = window.DESK_CCH || {};
    if (window.DESK_CCH[c.k] == null) { try { await loadScript("data/cc/" + c.k + ".js" + CCV); } catch (e) { staleCheck(true); return ""; } }
    const x = window.DESK_CCH[c.k];
    if (!x || typeof x !== "object" || x.c !== c.company) { staleCheck(true); return ""; }
    return citeAll(x.h || "");
  }
  async function ovHtml(o) {
    window.DESK_OVH = window.DESK_OVH || {};
    if (window.DESK_OVH[o.k] == null) { try { await loadScript("data/cc/" + o.k + ".js" + CCV); } catch (e) { staleCheck(true); return ""; } }
    const x = window.DESK_OVH[o.k];
    if (!x || typeof x !== "object" || x.c !== o.sector + (o.ind || "")) { staleCheck(true); return ""; }
    return citeAll(raInto(rateTables(dirInto(watchUp(watchedTidy(x.h || "")), o.shifts || []), o.sector), o.sector, o.ind || ""));
  }
  // "Where the industry is heading": sources as small labels, and each shift's momentum - how many of the
  // industry's companies talked about it, quarter by quarter (counted in code from their concall summaries)
  function dirInto(html, shifts) {
    const box = document.createElement("div"); box.innerHTML = html;
    const h = [...box.querySelectorAll("h2,h3")].find((e) => /where the industry is heading/i.test(e.textContent));
    if (!h) return html;
    h.classList.add("dirh");
    // sources as small numbers (tap one to see it), listed once under the section
    const srcs = [];
    const num = (t) => { t = t.trim(); let i = srcs.indexOf(t); if (i < 0) { srcs.push(t); i = srcs.length - 1; } return i + 1; };
    let lastN = h;
    for (let n = h.nextElementSibling; n && !/^H[12]$/.test(n.tagName); n = n.nextElementSibling) {
      lastN = n;
      n.innerHTML = n.innerHTML.replace(/\s*\[([^\]<>]{3,3000})\]/g, (m, t) => citeMark(t, num));
    }
    if (srcs.length) {
      const l = document.createElement("div"); l.className = "cnl";
      l.innerHTML = `<b>Sources</b> ` + srcs.map((t, i) => `<span><i>${i + 1}</i> ${t}</span>`).join("");
      lastN.after(l);
    }
    if (shifts.length) {
      const st = { early: "early", scaling: "scaling", mainstream: "mainstream" };
      const strip = document.createElement("div"); strip.className = "shifts";
      strip.innerHTML = `<div class="m">Momentum - how many of the industry's companies talked about each shift on their concalls, quarter by quarter:</div>` + shifts.map((x) =>
        `<div class="shift"><b>${esc(x.name)}</b>${x.stage ? ` <span class="sst ${esc(x.stage)}">${esc(st[x.stage] || x.stage)}</span>` : ""}
          <span class="sser">${(x.series || []).map(([q, n, t]) => `<span class="sq" title="${esc(q)}: ${n} of ${t} companies"><i style="height:${t ? Math.max(3, Math.round((30 * n) / t)) : 3}px"></i><em>${esc(q.replace(/^Q(\d) FY(\d\d)$/, "Q$1'$2"))}</em><small>${n}/${t}</small></span>`).join("")}</span>
          <span class="m">signals: ${esc((x.kw || []).slice(0, 5).join(", "))}</span></div>`).join("");
      let last = h; for (let n = h.nextElementSibling; n && !/^H[12]$/.test(n.tagName); n = n.nextElementSibling) last = n;
      last.after(strip);
    }
    return box.innerHTML;
  }
  // A reference in brackets becomes a small mark so the eye stays on the sentence: up to 3 sources as small
  // numbers, more as one "8 sources" mark; tap either to see them.
  function citeMark(t, num) {
    const parts = t.split(/\s*;\s*/).filter(Boolean);
    const q = (x) => x.replace(/"/g, "&quot;");
    if (parts.length > 3) {
      parts.forEach((p) => num(p));
      return `<sup class="cn"><a tabindex="0" data-src="${q(parts.join("\n"))}">${parts.length} sources</a></sup>`;
    }
    return `<sup class="cn">${parts.map((p) => `<a tabindex="0" data-src="${q(p)}">${num(p)}</a>`).join(",")}</sup>`;
  }
  const REFX = /concall|con-call|earnings call|\bdeck\b|presentation|filing|annual report|analysis,|\bQ[1-4] ?FY ?\d{2}|\bH[12] ?FY|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4}/i;
  // every other reference in brackets anywhere in a concall summary or industry overview, listed once at the end
  function citeAll(html) {
    const box = document.createElement("div"); box.innerHTML = html;
    const srcs = [];
    const num = (t) => { t = t.trim(); let i = srcs.indexOf(t); if (i < 0) { srcs.push(t); i = srcs.length - 1; } return i + 1; };
    box.querySelectorAll("p,li,td").forEach((n) => {
      if (n.querySelector("p,li,td") || n.closest(".cnl")) return;
      if (!/\[[^\]]{3,}\]/.test(n.innerHTML)) return;
      n.innerHTML = n.innerHTML.replace(/\s*\[([^\]<>]{3,3000})\]/g, (m, t) => REFX.test(t) ? citeMark(t, num) : m);
    });
    if (!srcs.length) return html;
    const l = document.createElement("div"); l.className = "cnl";
    l.innerHTML = `<b>Sources</b> ` + srcs.map((t, i) => `<span><i>${i + 1}</i> ${t}</span>`).join("");
    box.appendChild(l);
    return box.innerHTML;
  }
  // "What to watch next quarter" sits just above the "Bullish vs cautious" table
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest(".cn a");
    const old = document.querySelector(".cntip");
    if (old) old.remove();
    if (!a) return;
    const tip = document.createElement("div"); tip.className = "cntip"; tip.style.whiteSpace = "pre-line"; tip.textContent = a.dataset.src;
    document.body.appendChild(tip);
    const r = a.getBoundingClientRect();
    tip.style.left = Math.max(8, Math.min(window.innerWidth - tip.offsetWidth - 8, r.left - 20)) + "px";
    tip.style.top = (r.bottom + window.scrollY + 6) + "px";
  });
  // "What we were watching": one compact table - status chip, company, what - grouped by status, long lists folded
  function watchedTidy(html) {
    const box = document.createElement("div"); box.innerHTML = html;
    const h = [...box.querySelectorAll("h2,h3")].find((e) => /what we were watching/i.test(e.textContent));
    const ul = h && h.nextElementSibling;
    if (!ul || !/^(UL|OL)$/.test(ul.tagName)) return html;
    const ST = [["✅", "showed up", "ok"], ["◐", "partly", "pt"], ["⏳", "not yet", "ny"], ["✖", "went the other way", "no"], ["—", "not discussed", "nd"]];
    const rows = [...ul.children].map((li) => {
      let t = li.innerHTML.trim();
      const st = ST.find((x) => t.startsWith(x[0])) || ST[4];
      t = t.replace(/^\s*(✅|◐|⏳|✖|—|❌)\s*/, "").replace(/^(showed up|partly|not yet|went the other way|not discussed)\s*[·:\-–]?\s*/i, "");
      const m = /^(?:<strong>|<b>)?([^:<]{2,60}?)(?:<\/strong>|<\/b>)?\s*:\s*(.*)$/s.exec(t);
      return { st, who: m ? m[1].trim() : "", what: m ? m[2] : t };
    });
    if (!rows.length) return html;
    rows.sort((a, b) => ST.indexOf(a.st) - ST.indexOf(b.st));
    const counts = ST.map((x) => [x, rows.filter((r) => r.st === x).length]).filter((x) => x[1]);
    const tr = (r) => `<tr><td><span class="wst ${r.st[2]}">${r.st[0]} ${r.st[1]}</span></td><td>${r.who ? `<b>${r.who}</b>` : ""}</td><td>${r.what}</td></tr>`;
    const wrap = document.createElement("div"); wrap.className = "wwatch";
    wrap.innerHTML = `<div class="m">${counts.map(([x, n]) => `<span class="wst ${x[2]}">${x[0]} ${n} ${x[1]}</span>`).join(" ")}</div>
      <table class="wtab">${rows.slice(0, 8).map(tr).join("")}</table>
      ${rows.length > 8 ? `<details><summary>${rows.length - 8} more</summary><table class="wtab">${rows.slice(8).map(tr).join("")}</table></details>` : ""}`;
    ul.replaceWith(wrap);
    return box.innerHTML;
  }
  // last touch on every page: BSE's "-$" suffix on some company names, and stray **bold** marks in one-liners
  function tidyText(root) {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const fix = [];
    for (let n = w.nextNode(); n; n = w.nextNode()) if (/-\$|\*\*|&amp;/.test(n.nodeValue)) fix.push(n);
    fix.forEach((n) => { n.nodeValue = n.nodeValue.replace(/(Ltd|Limited|Ltd\.)-\$/g, "$1").replace(/\*\*/g, "").replace(/&amp;/g, "&"); });
    root.querySelectorAll("a[title],[title]").forEach((e) => { if (/-\$/.test(e.title)) e.title = e.title.replace(/-\$/g, ""); });
  }
  function watchUp(html) {
    const box = document.createElement("div"); box.innerHTML = html;
    const hs = [...box.querySelectorAll("h1,h2,h3,h4")];
    const w = hs.find((e) => /what to watch/i.test(e.textContent)), b = hs.find((e) => /bullish/i.test(e.textContent));
    if (!w || !b || w.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) return html;
    const part = [w];
    for (let n = w.nextElementSibling; n && !/^H[1-4]$/.test(n.tagName); n = n.nextElementSibling) part.push(n);
    part.forEach((n) => b.parentNode.insertBefore(n, b));
    return box.innerHTML;
  }
  // read-across signals for the sector (or industry), placed in its overview just above "Company one-liners"
  function raInto(html, sector, ind) {
    const calls = (window.DESK_CONCALLS || {}).calls || [];
    const inSec = (m) => { const c = calls.find((x) => x.code === m.code); return c && c.sector === sector && (!ind || c.ind === ind); };
    const ra = RA().filter((r) => r.matches.some(inSec) || (!ind && r.sector === sector)).slice(0, 6);
    if (!ra.length) return html;
    const block = `<h2>Read-across <span class="m" style="font-weight:400;font-size:13px">what big companies' calls signal for this space · matched from each company's own call</span></h2>
      ${ra.map((r) => { const ms = r.matches.filter(inSec); const show = ms.length ? ms : r.matches;
        return `<div class="icn"><div class="t">${raDir(r)} <a href="#companies/${encodeURIComponent(r.src)}">${esc(r.src)}</a> <span class="m">(${esc(r.quarter)})</span>: ${esc(r.trend)}</div>
          <ul>${show.slice(0, 5).map((m) => `<li><a href="#companies/${encodeURIComponent(m.company)}">${esc(m.company)}</a>${raRet(m, r)} <span class="m">- "${esc((m.why || "").replace(/^[-–•\s]+/, "").replace(/^Tone:\s*\w+\s*-\s*/i, ""))}"</span></li>`).join("")}</ul></div>`; }).join("")}`;
    const box = document.createElement("div"); box.innerHTML = html;
    const h = [...box.querySelectorAll("h2,h3,h4")].find((e) => /one-?liners/i.test(e.textContent));
    if (h) h.insertAdjacentHTML("beforebegin", block); else box.insertAdjacentHTML("beforeend", block);
    return box.innerHTML;
  }
  // overview tables listing companies with their tone (e.g. "Bullish vs cautious") get two more columns:
  // the management rating and the logic behind it, from each company's latest graded call
  function rateTables(html, sector) {
    if (!/<table/i.test(html)) return html;
    const calls = ((window.DESK_CONCALLS || {}).calls || []).filter((c) => c.sector === sector);
    const latest = new Map();
    calls.forEach((c) => { const o = latest.get(c.code); if (!o || o.date < c.date) latest.set(c.code, c); });
    const pick = (name) => [...latest.values()].find((c) => sameCo(c.company, name));
    const box = document.createElement("div"); box.innerHTML = html;
    box.querySelectorAll("table").forEach((t) => {
      const head = t.querySelector("tr");
      if (!head) return;
      const hs = [...head.children].map((h) => h.textContent.trim().toLowerCase());
      if (hs[0] !== "company" || !hs.some((h) => h.includes("tone") || h.includes("view") || h.includes("stance"))) return;
      head.insertAdjacentHTML("beforeend", "<th>Mgmt rating</th><th>Why this rating</th>");
      [...t.querySelectorAll("tr")].slice(1).forEach((tr) => {
        const name = (tr.children[0] || {}).textContent || "";
        const c = pick(name.replace(/\*/g, "").trim());
        if (!c || !(c.ex || {}).v) { tr.insertAdjacentHTML("beforeend", `<td class="m">${c ? "grading…" : "–"}</td><td></td>`); return; }
        tr.insertAdjacentHTML("beforeend", `<td style="white-space:nowrap">${scoreBadge(c)}</td>
          <td class="why2"><span class="m">${esc(scoreParts(c).map(([k, v, m]) => `${k} ${v}/${m}`).join(" + "))}</span><br>
            ${exChip(c)} <span class="m">Market wanted:</span> ${esc(c.ex.focus || "")} <span class="m">→</span> ${esc(c.ex.line || "")}
            ${c.dl && c.dl.v ? `<br>${dlChip(c)} ${esc(c.dl.line || "")}` : ""}</td>`);
      });
    });
    return box.innerHTML;
  }
  // the site is rebuilt several times a day; a page left open (tablet!) reloads itself when it is out of date
  let staleBusy = false;
  async function staleCheck(force) {
    if (!BUILD || staleBusy) return;
    staleBusy = true;
    try {
      await loadScript("data/build.js?t=" + Date.now());
      if (window.DESK_BUILD_NOW && window.DESK_BUILD_NOW !== BUILD) {
        const b = document.createElement("div"); b.className = "updbar"; b.textContent = "The site has just been updated - loading the new version…";
        document.body.appendChild(b);
        setTimeout(() => location.reload(), force ? 300 : 1200);
      }
    } catch (e) { /* offline - try later */ }
    staleBusy = false;
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) staleCheck(); });
  setInterval(() => { if (!document.hidden) staleCheck(); }, 10 * 60 * 1000);
  async function ccText() {
    if (!window.DESK_CCTEXT) { try { await loadScript("data/cctext.js" + CCV); } catch (e) { window.DESK_CCTEXT = {}; } }
    return window.DESK_CCTEXT;
  }
  async function getBsIdx() {
    if (!window.DESK_BSIDX || Array.isArray(window.DESK_BSIDX)) { try { await loadScript("data/bsindex.js"); } catch (e) { /* none yet */ } }
    if (!window.DESK_BSIDX || Array.isArray(window.DESK_BSIDX)) window.DESK_BSIDX = { have: {}, meta: {} };
    return window.DESK_BSIDX;
  }
  async function getTimeline(codes, name) {
    if (!window.DESK_TLIDX) { try { await loadScript("data/tlindex.js"); } catch (e) { window.DESK_TLIDX = {}; } }
    const I = window.DESK_TLIDX;
    const keys = Object.keys(I).filter((k) => (I[k].code && codes.includes(I[k].code)) || (!I[k].code && I[k].name && sameCo(I[k].name, name)));
    window.DESK_TL = window.DESK_TL || {};
    let all = [];
    for (const k of keys) {
      if (!window.DESK_TL[k]) { try { await loadScript("data/tl/" + k + ".js" + CCV); } catch (e) { /* none */ } }
      all = all.concat(window.DESK_TL[k] || []);
    }
    const seen = new Set();
    return all.filter((e) => !seen.has(e.u) && seen.add(e.u)).sort((a, b) => (a.d < b.d ? 1 : -1));
  }
  const TLK = { concall: ["Concall", "--s1"], deck: ["Deck", "--s3"], pivot: ["Pivot", "--s5"], result: ["Results", "--s2"],
    order: ["Order", "--s4"], broker: ["Broker", "--neu"], story: ["Price story", "--caution"], policy: ["Govt", "--s6"] };
  // follow-through: what a later concall said about this event
  const FTV = { showed: ["✅ Showed up", "pos"], partly: ["◐ Partly", "cau"], notyet: ["⏳ Not yet", "neu"], reversed: ["✖ Went the other way", "neg"], silent: ["— Not addressed", "neu"] };
  const ftLine = (f) => f && FTV[f.v] ? `<div class="ftv ftv-${FTV[f.v][1]}">→ ${esc(f.q || "Next")} call: <b>${FTV[f.v][0]}</b>${f.x ? " · " + esc(f.x) : ""}</div>` : "";
  function timelineHtml(list) {
    let month = "";
    return list.map((e) => {
      const m = new Date(e.d + "T00:00").toLocaleDateString("en-IN", { month: "short", year: "numeric" });
      const head = m !== month ? `<div class="tlm">${m}</div>` : ""; month = m;
      const [lbl, col] = TLK[e.k] || [e.k, "--neu"];
      return `${head}<div class="tle"><span class="m tld">${esc(e.d.slice(8))}</span><span class="kc" style="background:var(${e.s === "-" ? "--neg" : col})">${lbl}</span>
        <span>${esc(e.t)}${fixLink(e.l) ? ` <a class="m" href="${esc(fixLink(e.l))}" target="_blank" rel="noopener">source</a>` : ""}${ftLine(e.f)}</span></div>`;
    }).join("");
  }
  async function getDir() {
    if (!window.DESK_DIR) { try { await loadScript("data/directory.js"); } catch (e) { window.DESK_DIR = []; } }
    return window.DESK_DIR;
  }
  const screenerLink = (code) => `https://www.screener.in/company/${code}/`;
  const concallRequestLink = (code, name) => `https://github.com/prasoonvj-del/concalls/issues/new?title=${encodeURIComponent("Concall: " + code + " " + name)}&body=${encodeURIComponent("Requested from the Market Desk website. Just press Submit - the latest concall is found on BSE and summarised within about 10 minutes; this issue closes itself.")}`;
  const REPO = "prasoonvj-del/concalls";
  // request buttons (they spend the AI allowance) show only on the owner's devices: open the site once with ?owner=1
  if (/[?&]owner=1/.test(location.search)) store.set("owner", true);
  if (/[?&]owner=0/.test(location.search)) store.set("owner", false);
  const isOwner = () => !!store.get("owner", false);
  const requestLink = (code, name) => `https://github.com/${REPO}/issues/new?title=${encodeURIComponent("Story: " + code + " " + name)}&body=${encodeURIComponent("Requested from the Market Desk website. Just press Submit - the story is written within about 10 minutes and this issue closes itself.")}`;
  async function getConcalls() {
    if (!window.DESK_CONCALLS) {
      try { await loadScript("data/concalls.js"); } catch (e) { window.DESK_CONCALLS = { calls: [], overviews: [] }; }
      // empty fields aren't shipped (smaller file): put the defaults back
      (window.DESK_CONCALLS.calls || []).forEach((c) => {
        c.metrics = c.metrics || {}; c.checks = c.checks || []; c.unchecked = c.unchecked || []; c.bse = c.bse || [];
        c.ex = c.ex || {}; c.dl = c.dl || {}; c.ft = c.ft || {}; c.prev_tone = c.prev_tone || ""; c.ind = c.ind || "";
      });
    }
    if (!window.DESK_RA) { try { await loadScript("data/readacross.js"); } catch (e) { window.DESK_RA = []; } }
    return window.DESK_CONCALLS;
  }
  async function getPres() {
    if (!window.DESK_PRES) {
      try { await loadScript("data/presentations.js"); } catch (e) { window.DESK_PRES = []; }
    }
    return window.DESK_PRES;
  }
  // a deck's summary lives in its own small file, fetched when the deck is on screen (or its row is opened)
  const deckBody = (d) => d.k ? `<div data-deckh="${esc(d.k)}" data-co="${esc(d.company)}"><div class="m">Loading the summary…</div></div>`
    : d.scan ? `<div class="m">The slides are images, so there's no text to summarise.</div>` : `<div class="m">Summary not written yet - it'll appear after a coming update.</div>`;
  async function fillDeck(el) {
    if (el.dataset.done) return;
    el.dataset.done = 1;
    const k = el.dataset.deckh;
    window.DESK_DECKH = window.DESK_DECKH || {};
    if (!window.DESK_DECKH[k]) { try { await loadScript("data/deck/" + k + ".js" + CCV, 12000); } catch (e) { el.innerHTML = `<div class="m">Couldn't load the summary - open the PDF.</div>`; return; } }
    const x = window.DESK_DECKH[k];
    el.innerHTML = x && x.c === el.dataset.co ? x.h : `<div class="m">Couldn't load the summary - open the PDF.</div>`;
  }
  // story citations: small numbers (1 2 3) per point instead of internal story ids; the headline shows on hover
  function numberRefs(root) {
    const B = currentBrief || {};
    const byId = Object.fromEntries((B.stories || []).map((s) => [String(s.id), s]));
    root.querySelectorAll(".bigcard td").forEach((td) => {  // the read column: colour it
      const t = td.textContent.trim();
      if (/^(Positive|Negative|Mixed|Neutral)$/i.test(t) && !td.querySelector(".rdv")) td.innerHTML = `<span class="rdv ${t.toLowerCase()}">${esc(t)}</span>`;
    });
    root.querySelectorAll("li, p, td, .sone").forEach((blk) => {
      let n = 0;
      blk.querySelectorAll(":scope > a.r, :scope > * > a.r").forEach((a) => {
        if (a.dataset.n) return;
        n += 1; a.dataset.n = n; a.textContent = n;
        const st = byId[String(a.dataset.id)];
        if (st) a.title = st.title;
      });
      // more than 3 story links in a row fold into one "15 stories" chip (tap to open), so the sentence reads first
      const runs = []; let run = [];
      blk.querySelectorAll(":scope > a.r, :scope > * > a.r").forEach((a) => {
        const prev = run[run.length - 1];
        let adj = !!prev;
        if (prev) { for (let x = prev.nextSibling; x && x !== a; x = x.nextSibling) if (x.nodeType !== 3 || /\S/.test(x.textContent.replace(/[,;]/g, ""))) { adj = false; break; } if (prev.parentNode !== a.parentNode) adj = false; }
        if (!adj) { if (run.length) runs.push(run); run = []; }
        run.push(a);
      });
      if (run.length) runs.push(run);
      runs.filter((r) => r.length > 3 && !r[0].closest(".rgrp")).forEach((r) => {
        const g = document.createElement("span"); g.className = "rgrp";
        const btn = document.createElement("a"); btn.className = "rgb"; btn.tabIndex = 0; btn.textContent = r.length + " stories";
        btn.onclick = (e) => { e.preventDefault(); e.stopPropagation(); g.classList.toggle("open"); };
        const box = document.createElement("span"); box.className = "rgl";
        r[0].before(g); g.append(btn, box);
        r.forEach((a) => { const sp = a.previousSibling; if (sp && sp.nodeType === 3 && !/\S/.test(sp.textContent.replace(/[,;]/g, ""))) sp.remove(); box.append(a); });
      });
    });
  }
  function fillDecks(root) {
    (root || document).querySelectorAll("[data-deckh]:not([data-done])").forEach((el) => { const dt = el.closest("details"); if (!dt || dt.open) fillDeck(el); });
  }
  document.addEventListener("click", (e) => {  // "Coming up" filter chips on Today
    const c = e.target.closest("[data-cuf]"); if (!c) return;
    const card = c.closest(".card"), k = c.dataset.cuf;
    card.querySelectorAll("[data-cuf]").forEach((x) => x.classList.toggle("on", x === c));
    card.querySelectorAll(".cu").forEach((r) => { r.style.display = !k || r.dataset.k === k ? "" : "none"; });
  });
  document.addEventListener("toggle", (e) => { if (e.target.open) e.target.querySelectorAll("[data-deckh]:not([data-done])").forEach(fillDeck); }, true);
  const dates = () => IDX.briefs.map((b) => b.date);
  const latest = () => (IDX.briefs.length ? IDX.briefs[IDX.briefs.length - 1].date : null);
  let current = null;
  let currentBrief = null;

  /* ------------------------------------------------------------ helpers */
  const norm = (s) => String(s || "").toLowerCase().replace(/&/g, " and ").replace(/['.]/g, "")
    .replace(/\b(limited|ltd|the)\b/g, "").replace(/[^a-z0-9]+/g, "");
  // same rules as names.py: a name may only extend another by a generic tail ("Prestige Estates" = "Prestige Estates
  // Projects"), never by a business word ("Mahindra & Mahindra" is not "Mahindra & Mahindra Financial Services")
  const GENERIC_TAIL = new Set(["projects", "industries", "industry", "india", "corporation", "corp", "company", "co", "inc", "group",
    "andspecialeconomiczone", "specialeconomiczone", "sez", "technologies", "technology", "tech", "enterprise", "international",
    "global", "incorporated", "indiaprivate", "indialimited", "infra"]);
  const ALIAS = { mandm: "mahindraandmahindra", mahindra: "mahindraandmahindra", landt: "larsenandtoubro", lt: "larsenandtoubro",
    sbi: "statebankofindia", ril: "relianceindustries", reliance: "relianceindustries", tcs: "tataconsultancyservices",
    hul: "hindustanunilever", airtel: "bhartiairtel", infy: "infosys", hcltech: "hcltechnologies", maruti: "marutisuzukiindia",
    zomato: "eternal", indigo: "interglobeaviation", adaniports: "adaniportsandspecialeconomiczone", kotak: "kotakmahindrabank" };
  // name matching runs millions of times on the Companies page: cache the normalised names
  const _nc = new Map();
  const normC = (s) => { let v = _nc.get(s); if (v === undefined) { v = norm(s); _nc.set(s, v); } return v; };
  // a coarse bucket key (alias, then generic tails stripped) - names that sameCo() could match share a bucket
  function coKey(n) {
    let k = normC(n); k = ALIAS[k] || k;
    for (let again = true; again;) {
      again = false;
      for (const t of GENERIC_TAIL) if (k.length - t.length > 3 && k.endsWith(t)) { k = k.slice(0, -t.length); again = true; break; }
    }
    return k;
  }
  // name -> values lookup that gives the same answers as scanning with sameCo(), without the scan
  function coIndex(list, nameOf, val = (x) => x) {
    const m = new Map();
    const ix = {
      add(n, v) { const k = coKey(n); let b = m.get(k); if (!b) m.set(k, (b = [])); b.push([n, v]); },
      all(n) { return (m.get(coKey(n)) || []).filter(([x]) => sameCo(x, n)).map((e) => e[1]); },
      first(n) { const b = m.get(coKey(n)); const e = b && b.find(([x]) => sameCo(x, n)); return e ? e[1] : undefined; },
    };
    (list || []).forEach((x) => ix.add(nameOf(x), val(x)));
    return ix;
  }
  function sameCo(a, b) {
    let x = normC(a), y = normC(b);
    if (!x || !y) return false;
    x = ALIAS[x] || x; y = ALIAS[y] || y;
    if (x === y) return true;
    const [sh, lo] = x.length < y.length ? [x, y] : [y, x];
    return sh.length > 3 && lo.startsWith(sh) && GENERIC_TAIL.has(lo.slice(sh.length));
  }
  const SENT = { "+": ["Positive", "p", "▲"], "-": ["Negative", "n", "▼"], "=": ["Neutral", "z", "•"] };
  const sentChip = (s) => { const t = SENT[s] || SENT["="]; return `<span class="sent ${t[1]}">${t[2]} ${t[0]}</span>`; };
  const impDots = (n) => `<span class="imp" title="Importance ${n} of 5">${"●".repeat(n)}${"○".repeat(5 - n)}</span>`;
  const when = (iso) => new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
  const fmt = (n) => Number(n).toLocaleString("en-IN");
  const plural = (n, w) => `${fmt(n)} ${n === 1 ? w : /[^aeiou]y$/.test(w) ? w.slice(0, -1) + "ies" : w + "s"}`;
  const watchlist = () => store.get("watchlist", []);
  const go = (h) => { location.hash = h; };
  const empty = (msg) => `<div class="empty">${msg}</div>`;

  /* ------------------------------------------------------------ tooltip */
  const tip = $("#tip");
  function showTip(html, ev) { tip.innerHTML = html; tip.hidden = false; moveTip(ev); }
  function moveTip(ev) {
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = ev.clientX + 14, y = ev.clientY + 14;
    if (x + w > innerWidth - 8) x = ev.clientX - w - 14;
    if (y + h > innerHeight - 8) y = ev.clientY - h - 14;
    tip.style.left = Math.max(8, x) + "px"; tip.style.top = Math.max(8, y) + "px";
  }
  function hideTip() { tip.hidden = true; }
  addEventListener("scroll", hideTip, { passive: true });

  /* ------------------------------------------------------------ charts (SVG) */
  const NS = "http://www.w3.org/2000/svg";
  const redraws = [];
  function svg(w, h) {
    const s = document.createElementNS(NS, "svg");
    s.setAttribute("viewBox", `0 0 ${w} ${h}`); s.setAttribute("width", w); s.setAttribute("height", h);
    s.setAttribute("class", "chart"); s.setAttribute("role", "img"); return s;
  }
  function el(name, attrs, parent, text) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }
  // bar with only its data-end rounded (4px), anchored at x0
  function barPath(x0, x1, y, h) {
    const r = Math.min(4, Math.abs(x1 - x0), h / 2);
    if (Math.abs(x1 - x0) < 0.5) return "";
    if (x1 > x0) return `M${x0},${y}H${x1 - r}Q${x1},${y} ${x1},${y + r}V${y + h - r}Q${x1},${y + h} ${x1 - r},${y + h}H${x0}Z`;
    return `M${x0},${y}H${x1 + r}Q${x1},${y} ${x1},${y + r}V${y + h - r}Q${x1},${y + h} ${x1 + r},${y + h}H${x0}Z`;
  }
  function trunc(s, n) { return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  function tableView(head, rows) {
    return `<details class="tablev"><summary>Show as table</summary><table><tr>${head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr>` +
      rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("") + "</table></details>";
  }
  function mount(host, draw) {
    const f = () => { host.innerHTML = ""; draw(host, Math.max(260, host.clientWidth)); };
    f(); redraws.push(f);
  }
  let rt;
  addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => redraws.forEach((f) => f()), 150); });

  /** Sector mood: negative stories to the left, positive to the right. */
  function divergingChart(host, rows) {
    mount(host, (h, W) => {
      const narrow = W < 520, labW = narrow ? 112 : 168, valW = 30, rowH = 30, barH = 16;
      const H = rows.length * rowH + 8;
      const s = svg(W, H);
      const mid = labW + (W - labW) / 2;
      const max = Math.max(1, ...rows.map((r) => Math.max(r.pos, r.neg)));
      const sc = ((W - labW) / 2 - valW - 4) / max;
      el("line", { x1: mid, x2: mid, y1: 0, y2: H, class: "axis" }, s);
      rows.forEach((r, i) => {
        const y = i * rowH + 4, by = y + (rowH - barH) / 2 - 2;
        const g = el("g", { class: "row" }, s);
        el("rect", { x: 0, y, width: W, height: rowH - 2, rx: 6, class: "hl", fill: "transparent" }, g);
        el("text", { x: labW - 10, y: by + barH - 3, "text-anchor": "end", class: "lab" }, g, trunc(r.label, narrow ? 15 : 24));
        if (r.neg) el("path", { d: barPath(mid - 1, mid - 1 - r.neg * sc, by, barH), fill: cssv("--neg") }, g);
        if (r.pos) el("path", { d: barPath(mid + 1, mid + 1 + r.pos * sc, by, barH), fill: cssv("--pos") }, g);
        if (r.neg) el("text", { x: mid - 6 - r.neg * sc, y: by + barH - 3, "text-anchor": "end", class: "val" }, g, r.neg);
        if (r.pos) el("text", { x: mid + 6 + r.pos * sc, y: by + barH - 3, class: "val" }, g, r.pos);
        const hit = el("rect", { x: 0, y, width: W, height: rowH, class: "hit" }, g);
        const html = r.tip || `<b>${esc(r.label)}</b><br>${plural(r.total, "story")}<br>` +
          `<span class="sw" style="background:${cssv("--pos")}"></span>${r.pos} positive<br>` +
          `<span class="sw" style="background:${cssv("--neg")}"></span>${r.neg} negative<br>` +
          `<span class="sw" style="background:${cssv("--neu")}"></span>${r.neu} neutral<br><span class="m">Tap to open the sector</span>`;
        hit.addEventListener("mousemove", (e) => showTip(html, e));
        hit.addEventListener("mouseleave", hideTip);
        hit.addEventListener("click", () => { hideTip(); r.onclick && r.onclick(); });
      });
      h.appendChild(s);
    });
  }

  /** Horizontal bars, one series. */
  function barChart(host, rows, unit) {
    mount(host, (h, W) => {
      const narrow = W < 520, labW = narrow ? 120 : 170, rowH = 28, barH = 15;
      const H = rows.length * rowH + 6;
      const s = svg(W, H);
      const max = Math.max(1, ...rows.map((r) => r.value));
      const sc = (W - labW - 40) / max;
      rows.forEach((r, i) => {
        const y = i * rowH + 3, by = y + (rowH - barH) / 2 - 2;
        const g = el("g", { class: "row" }, s);
        el("rect", { x: 0, y, width: W, height: rowH - 2, rx: 6, class: "hl", fill: "transparent" }, g);
        el("text", { x: labW - 10, y: by + barH - 3, "text-anchor": "end", class: "lab" }, g, trunc(r.label, narrow ? 16 : 24));
        el("path", { d: barPath(labW, labW + r.value * sc, by, barH), fill: cssv("--s1") }, g);
        el("text", { x: labW + r.value * sc + 6, y: by + barH - 3, class: "val" }, g, r.value);
        const hit = el("rect", { x: 0, y, width: W, height: rowH, class: "hit" }, g);
        const html = `<b>${esc(r.label)}</b><br>${plural(r.value, unit)}${r.note ? "<br>" + r.note : ""}`;
        hit.addEventListener("mousemove", (e) => showTip(html, e));
        hit.addEventListener("mouseleave", hideTip);
        hit.addEventListener("click", () => { hideTip(); r.onclick && r.onclick(); });
      });
      h.appendChild(s);
    });
  }

  /** Lines over time with a crosshair tooltip. */
  function lineChart(host, xs, series) {
    mount(host, (h, W) => {
      const H = 230, L = 34, R = 14, T = 10, B = 26;
      const s = svg(W, H);
      const max = Math.max(1, ...series.flatMap((se) => se.values));
      const step = Math.pow(10, Math.floor(Math.log10(max)));
      const top = Math.ceil(max / step) * step;
      const x = (i) => L + (xs.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (xs.length - 1));
      const y = (v) => T + (H - T - B) * (1 - v / top);
      for (let k = 0; k <= 4; k++) {
        const v = (top * k) / 4, yy = y(v);
        el("line", { x1: L, x2: W - R, y1: yy, y2: yy, class: "gridl" }, s);
        el("text", { x: L - 6, y: yy + 4, "text-anchor": "end" }, s, Math.round(v));
      }
      const every = Math.ceil(xs.length / Math.max(2, Math.floor((W - L - R) / 70)));
      xs.forEach((d, i) => {
        if (i % every === 0 || i === xs.length - 1)
          el("text", { x: x(i), y: H - 6, "text-anchor": "middle" }, s, !/^\d{4}-\d\d-\d\d/.test(d) ? d : xs.length > 120 ? d.slice(5, 7) + "/" + d.slice(2, 4) : d.slice(8) + "/" + d.slice(5, 7));
      });
      series.forEach((se) => {
        const pts = se.values.map((v, i) => `${x(i)},${y(v)}`).join(" ");
        el("polyline", { points: pts, fill: "none", stroke: se.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, s);
        const li = se.values.length - 1;
        el("circle", { cx: x(li), cy: y(se.values[li]), r: 4, fill: se.color, stroke: cssv("--surface"), "stroke-width": 2 }, s);
      });
      const cross = el("line", { x1: 0, x2: 0, y1: T, y2: H - B, stroke: cssv("--text-2"), "stroke-width": 1, "stroke-dasharray": "3 3", visibility: "hidden" }, s);
      const ov = el("rect", { x: L, y: T, width: W - L - R, height: H - T - B, fill: "transparent" }, s);
      const at = (e) => {
        const r = s.getBoundingClientRect();
        const px = ((e.clientX - r.left) / r.width) * W;
        let best = 0;
        xs.forEach((_, i) => { if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i; });
        return best;
      };
      ov.addEventListener("mousemove", (e) => {
        const i = at(e);
        cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
        const rows = series.map((se) => [se, se.values[i]]).sort((a, b) => b[1] - a[1]);
        showTip(`<b>${esc(xs[i])}</b><br>` + rows.map(([se, v]) =>
          `<span class="sw" style="background:${se.color}"></span>${esc(se.name)}: ${v}`).join("<br>"), e);
      });
      ov.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
      h.appendChild(s);
    });
  }

  /** Stacked horizontal bars (concall tone mix per sector). */
  function stackChart(host, rows, keys) {
    mount(host, (h, W) => {
      const narrow = W < 520, labW = narrow ? 120 : 190, rowH = 28, barH = 15;
      const H = rows.length * rowH + 6;
      const s = svg(W, H);
      const max = Math.max(1, ...rows.map((r) => keys.reduce((a, k) => a + (r.parts[k.key] || 0), 0)));
      const sc = (W - labW - 40) / max;
      rows.forEach((r, i) => {
        const y = i * rowH + 3, by = y + (rowH - barH) / 2 - 2;
        const g = el("g", { class: "row" }, s);
        el("rect", { x: 0, y, width: W, height: rowH - 2, rx: 6, class: "hl", fill: "transparent" }, g);
        el("text", { x: labW - 10, y: by + barH - 3, "text-anchor": "end", class: "lab" }, g, trunc(r.label, narrow ? 16 : 26));
        let x0 = labW, tot = 0;
        keys.forEach((k, ki) => {
          const v = r.parts[k.key] || 0;
          if (!v) return;
          const w = v * sc - 2;
          const isLast = keys.slice(ki + 1).every((k2) => !(r.parts[k2.key] || 0));
          if (isLast) el("path", { d: barPath(x0, x0 + Math.max(1, w), by, barH), fill: k.color }, g);
          else el("rect", { x: x0, y: by, width: Math.max(1, w), height: barH, fill: k.color }, g);
          x0 += v * sc; tot += v;
        });
        el("text", { x: x0 + 4, y: by + barH - 3, class: "val" }, g, tot);
        const hit = el("rect", { x: 0, y, width: W, height: rowH, class: "hit" }, g);
        const html = `<b>${esc(r.label)}</b><br>` + keys.map((k) =>
          `<span class="sw" style="background:${k.color}"></span>${k.key}: ${r.parts[k.key] || 0}`).join("<br>");
        hit.addEventListener("mousemove", (e) => showTip(html, e));
        hit.addEventListener("mouseleave", hideTip);
        hit.addEventListener("click", () => { hideTip(); r.onclick && r.onclick(); });
      });
      h.appendChild(s);
    });
  }
  /** Scatter: one dot per company, dashed medians, hover + tap. */
  function scatterChart(host, pts, xl, yl) {
    mount(host, (h, W) => {
      const H = 300, L = 46, R = 16, T = 12, B = 40;
      const s = svg(W, H);
      const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
      const pad = (lo, hi) => { const d = (hi - lo) || Math.abs(hi) || 1; return [lo - d * 0.08, hi + d * 0.08]; };
      const [x0, x1] = pad(Math.min(0, ...xs), Math.max(...xs)), [y0, y1] = pad(Math.min(0, ...ys), Math.max(...ys));
      const X = (v) => L + ((v - x0) / (x1 - x0)) * (W - L - R), Y = (v) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
      for (let k = 0; k <= 4; k++) {
        const vy = y0 + ((y1 - y0) * k) / 4, vx = x0 + ((x1 - x0) * k) / 4;
        el("line", { x1: L, x2: W - R, y1: Y(vy), y2: Y(vy), class: "gridl" }, s);
        el("text", { x: L - 6, y: Y(vy) + 4, "text-anchor": "end" }, s, Math.round(vy * 10) / 10);
        el("text", { x: X(vx), y: H - B + 16, "text-anchor": "middle" }, s, Math.round(vx * 10) / 10);
      }
      if (x0 < 0) el("line", { x1: X(0), x2: X(0), y1: T, y2: H - B, class: "axis" }, s);
      if (y0 < 0) el("line", { x1: L, x2: W - R, y1: Y(0), y2: Y(0), class: "axis" }, s);
      const med = (a) => { const b = a.slice().sort((p, q) => p - q), m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; };
      const mx = med(xs), my = med(ys);
      el("line", { x1: X(mx), x2: X(mx), y1: T, y2: H - B, stroke: cssv("--muted"), "stroke-dasharray": "4 4", "stroke-width": 1 }, s);
      el("line", { x1: L, x2: W - R, y1: Y(my), y2: Y(my), stroke: cssv("--muted"), "stroke-dasharray": "4 4", "stroke-width": 1 }, s);
      el("text", { x: (L + W - R) / 2, y: H - 4, "text-anchor": "middle" }, s, xl);
      const yt = el("text", { x: 12, y: (T + H - B) / 2, "text-anchor": "middle", transform: `rotate(-90 12 ${(T + H - B) / 2})` }, s, yl);
      yt.setAttribute("class", "val");
      pts.forEach((p) => {
        const dot = el("circle", { cx: X(p.x), cy: Y(p.y), r: 5, fill: p.color || cssv("--s1"), stroke: cssv("--surface"), "stroke-width": 2, style: "cursor:pointer" }, s);
        const hit = el("circle", { cx: X(p.x), cy: Y(p.y), r: 12, fill: "transparent", style: "cursor:pointer" }, s);
        const html = `<b>${esc(p.label)}</b><br>${esc(xl)}: ${p.x}<br>${esc(yl)}: ${p.y}${p.note ? "<br>" + p.note : ""}<br><span class="m">Tap to open</span>`;
        hit.addEventListener("mousemove", (e) => { dot.setAttribute("r", 7); showTip(html, e); });
        hit.addEventListener("mouseleave", () => { dot.setAttribute("r", 5); hideTip(); });
        hit.addEventListener("click", () => { hideTip(); p.onclick && p.onclick(); });
      });
      h.appendChild(s);
    });
  }

  /** Ranked bars that may be negative (growth, margin change). */
  function rankChart(host, rows, unit) {
    mount(host, (h, W) => {
      const narrow = W < 520, labW = narrow ? 120 : 190, rowH = 26, barH = 14;
      const H = rows.length * rowH + 6, s = svg(W, H);
      const hasNeg = rows.some((r) => r.value < 0);
      const lo = Math.min(0, ...rows.map((r) => r.value)), hi = Math.max(0, ...rows.map((r) => r.value));
      const span = W - labW - (hasNeg ? 90 : 50);
      const sc = span / ((hi - lo) || 1);
      const zero = labW + (hasNeg ? 40 : 0) + -lo * sc;
      if (hasNeg) el("line", { x1: zero, x2: zero, y1: 0, y2: H, class: "axis" }, s);
      rows.forEach((r, i) => {
        const y = i * rowH + 3, by = y + (rowH - barH) / 2 - 2;
        const g = el("g", { class: "row" }, s);
        el("rect", { x: 0, y, width: W, height: rowH - 2, rx: 6, class: "hl", fill: "transparent" }, g);
        el("text", { x: labW - 10, y: by + barH - 3, "text-anchor": "end", class: "lab" }, g, trunc(r.label, narrow ? 16 : 26));
        const end = zero + r.value * sc;
        el("path", { d: barPath(zero, end, by, barH), fill: r.color || cssv("--s1") }, g);
        el("text", { x: r.value >= 0 ? end + 5 : end - 5, y: by + barH - 3, "text-anchor": r.value >= 0 ? "start" : "end", class: "val" }, g,
          (Math.round(r.value * 10) / 10) + (r.flag ? " ⚠" : ""));
        const hit = el("rect", { x: 0, y, width: W, height: rowH, class: "hit" }, g);
        const html = `<b>${esc(r.label)}</b><br>${Math.round(r.value * 100) / 100} ${esc(unit)}${r.note ? "<br>" + r.note : ""}${r.flag ? "<br>⚠ not stated word-for-word in the transcript (likely calculated)" : ""}`;
        hit.addEventListener("mousemove", (e) => showTip(html, e));
        hit.addEventListener("mouseleave", hideTip);
        hit.addEventListener("click", () => { hideTip(); r.onclick && r.onclick(); });
      });
      h.appendChild(s);
    });
  }

  /** Lines on a free (non-zero) scale, e.g. prices rebased to 100. */
  function indexChart(host, xs, series, unit, bands, height) {
    mount(host, (h, W) => {
      const H = height || 260, L = 44, R = 14, T = 10, B = 26;
      const s = svg(W, H);
      const all = series.flatMap((se) => se.values.filter((v) => v != null));
      let lo = Math.min(...all), hi = Math.max(...all);
      const padv = (hi - lo) * 0.08 || 1; lo -= padv; hi += padv;
      const x = (i) => L + (xs.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (xs.length - 1));
      const y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
      for (let k = 0; k <= 4; k++) {
        const v = lo + ((hi - lo) * k) / 4, yy = y(v);
        el("line", { x1: L, x2: W - R, y1: yy, y2: yy, class: "gridl" }, s);
        el("text", { x: L - 6, y: yy + 4, "text-anchor": "end" }, s, Math.round(v));
      }
      if (lo < 100 && hi > 100 && unit === "index") el("line", { x1: L, x2: W - R, y1: y(100), y2: y(100), class: "axis" }, s);
      (bands || []).forEach((b) => {
        const r1 = el("rect", { x: x(b.i0), y: T, width: Math.max(3, x(b.i1) - x(b.i0)), height: H - T - B, fill: b.color, opacity: 0.16 }, s);
        if (b.label) el("text", { x: (x(b.i0) + x(b.i1)) / 2, y: T + 11, "text-anchor": "middle", style: "font-size:10px;font-weight:600", fill: b.color }, s, b.label);
        return r1;
      });
      const every = Math.ceil(xs.length / Math.max(2, Math.floor((W - L - R) / 70)));
      xs.forEach((d, i) => {
        if (i % every === 0 || i === xs.length - 1)
          el("text", { x: x(i), y: H - 6, "text-anchor": "middle" }, s, !/^\d{4}-\d\d-\d\d/.test(d) ? d : xs.length > 120 ? d.slice(5, 7) + "/" + d.slice(2, 4) : d.slice(8) + "/" + d.slice(5, 7));
      });
      series.forEach((se) => {
        let path = "", pen = false;
        se.values.forEach((v, i) => {
          if (v == null) { pen = false; return; }
          path += (pen ? "L" : "M") + x(i).toFixed(1) + "," + y(v).toFixed(1); pen = true;
        });
        el("path", { d: path, fill: "none", stroke: se.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, s);
        let li = se.values.length - 1; while (li > 0 && se.values[li] == null) li--;
        el("circle", { cx: x(li), cy: y(se.values[li]), r: 4, fill: se.color, stroke: cssv("--surface"), "stroke-width": 2 }, s);
      });
      const cross = el("line", { x1: 0, x2: 0, y1: T, y2: H - B, stroke: cssv("--text-2"), "stroke-width": 1, "stroke-dasharray": "3 3", visibility: "hidden" }, s);
      const ov = el("rect", { x: L, y: T, width: W - L - R, height: H - T - B, fill: "transparent" }, s);
      const at = (e) => {
        const r = s.getBoundingClientRect();
        const px = ((e.clientX - r.left) / r.width) * W;
        return Math.max(0, Math.min(xs.length - 1, Math.round(((px - L) / (W - L - R)) * (xs.length - 1))));
      };
      ov.addEventListener("mousemove", (e) => {
        const i = at(e);
        cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
        const rows = series.map((se) => [se, se.values[i]]).filter((r) => r[1] != null).sort((a, b) => b[1] - a[1]);
        showTip(`<b>${esc(xs[i])}</b><br>` + rows.map(([se, v]) =>
          `<span class="sw" style="background:${se.color}"></span>${esc(se.name)}: ${Math.round(v * 10) / 10}${se.raw ? " <span class='m'>(" + se.raw[i] + ")</span>" : ""}`).join("<br>"), e);
      });
      ov.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
      h.appendChild(s);
    });
  }
  /** Tiny inline trend line for tiles. */
  function spark(vals, color, w = 110, h = 30) {
    const v = vals.filter((x) => x != null);
    if (v.length < 2) return "";
    const lo = Math.min(...v), hi = Math.max(...v), d = hi - lo || 1;
    const pts = v.map((x, i) => `${((i / (v.length - 1)) * (w - 4) + 2).toFixed(1)},${(h - 3 - ((x - lo) / d) * (h - 6)).toFixed(1)}`).join(" ");
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
  }
  const pct = (v) => (v == null ? "–" : (v > 0 ? "+" : "") + (Math.round(v * 10) / 10) + "%");
  // a results line from whatever figures the results headline gave: growth first, else the amounts
  const resBrief = (r) => {
    const bits = [];
    if (r.rev_yoy != null) bits.push(`revenue <span class="${pctCls(r.rev_yoy)}">${pct(r.rev_yoy)}</span>`);
    if (r.pat_yoy != null) bits.push(`profit <span class="${pctCls(r.pat_yoy)}">${pct(r.pat_yoy)}</span>`);
    if (!bits.length && r.revenue != null) bits.push(`revenue Rs ${fmtM(r.revenue)} cr`);
    if (r.pat_yoy == null && r.profit != null) bits.push(r.profit < 0 ? `<span class="dn">loss Rs ${fmtM(-r.profit)} cr</span>` : `profit Rs ${fmtM(r.profit)} cr`);
    return bits.length ? bits.join(", ") : `<span class="m">reported${r.quarter ? " " + esc(r.quarter) : ""} - no figures in the headline</span>`;
  };
  const pctCls = (v) => (v == null ? "m" : v >= 0 ? "up" : "dn");
  const PAL = ["--s1", "--s2", "--s3", "--s4", "--s5"];
  const fixLinks = (T, keys) => keys.forEach((k) => (T[k] || []).forEach((r) => {
    if (r.link && r.link.startsWith("g:")) r.link = "https://news.google.com/rss/articles/" + r.link.slice(2) + "?oc=5";
    else if (r.link && /^[\w-]+\.pdf$/i.test(r.link)) r.link = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/" + r.link;
  }));
  // Today's Week ahead: a small file of its own, so the front page doesn't wait for the whole trackers file
  async function getWA() {
    if (window.DESK_TRACK) return window.DESK_TRACK;
    if (!window.DESK_WA) {
      try { await loadScript("data/weekahead.js"); fixLinks(window.DESK_WA.trackers || {}, ["events", "events_clean", "policy", "policy_clean"]); }
      catch (e) { return getTrack(); }
    }
    return window.DESK_WA;
  }
  async function getTrack() {
    if (!window.DESK_TRACK) {
      try { await loadScript("data/trackers.js"); } catch (e) { window.DESK_TRACK = { trackers: {}, markets: { series: [] }, weekly: { reviews: [] } }; }
      const T = window.DESK_TRACK.trackers || {};  // links are shipped as their Google News token
      ["results", "orders", "calls", "pivots", "events", "policy"].forEach((k) => (T[k] || []).forEach((r) => {
        if (r.link && r.link.startsWith("g:")) r.link = "https://news.google.com/rss/articles/" + r.link.slice(2) + "?oc=5";
        else if (r.link && /^[\w-]+\.pdf$/i.test(r.link)) r.link = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/" + r.link;
      }));
    }
    if (!window.DESK_RA) { try { await loadScript("data/readacross.js"); } catch (e) { window.DESK_RA = []; } }
    return window.DESK_TRACK;
  }

  const PIVOT_LBL = { capacity: "Capacity", order: "Big order", legal: "Legal / case", approval: "Approval", strategy: "Strategy shift",
    "m&a": "M&A", funding: "Funding / debt", rating: "Credit rating", management: "Management", "debt reduction & fund-raising": "Funding / debt",
    "debt reduction": "Funding / debt", "m&a & consolidation": "M&A", "capacity expansion": "Capacity", product: "Strategy shift", ownership: "M&A" };
  const fixLink = (l) => (!l ? "" : /^(https?:|#)/.test(l) ? l : /\.pdf$/i.test(l) ? "https://www.bseindia.com/xml-data/corpfiling/AttachLive/" + l : "");
  const pivotLine = (r0, showCo = true) => { const r = Object.assign({}, r0, { link: fixLink(r0.link) }); return pivotLine0(r, showCo); };
  const pivotLine0 = (r, showCo = true) => `<div class="pv"><span class="kc" style="background:var(${r.sent === "-" ? "--neg" : "--s1"})">${esc(PIVOT_LBL[r.type] || r.type || "Pivot")}</span>
    ${showCo ? `<a href="#companies/${encodeURIComponent(r.company)}"><b>${esc(r.company)}</b></a> - ` : ""}${esc(r.what)}
    ${r.theme && !/^(capacity expansion|m&a|debt reduction|legal|other)/i.test(themeOf(r.theme)) ? ` <a class="thchip" href="#trackers/themes" onclick="localStorage.setItem('pivtheme', JSON.stringify(${esc(JSON.stringify(themeOf(r.theme)))}))">${esc(themeOf(r.theme))}</a>` : ""}${r.src ? ` <span class="m">(${esc(r.src)})</span>` : ""}
    ${r.why ? `<div class="m">→ ${esc(r.why)} · ${esc(r.date.slice(5))} · <a href="${esc(r.link)}" target="_blank" rel="noopener">source</a></div>` : `<div class="m">${esc(r.date.slice(5))} · <a href="${esc(r.link)}" target="_blank" rel="noopener">source</a></div>`}</div>`;
  const median = (a) => { const b = a.slice().sort((p, q) => p - q), m = b.length >> 1; return b.length ? (b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2) : null; };
  const isWatch = (name) => watchlist().some((w) => sameCo(name, w) || String(name).toLowerCase().includes(w.toLowerCase()));
  const legend = (items) => `<div class="legend">${items.map(([n, c]) => `<span><i style="background:${c}"></i>${esc(n)}</span>`).join("")}</div>`;

  /* ------------------------------------------------------------ company context (concall + deck + trackers in one place) */
  let ctxReady = null;
  const loadCtx = () => (ctxReady = ctxReady || Promise.all([getConcalls(), getPres(), getTrack()]));
  // the investor deck that goes with a concall: same company, filed within ~2 months of the call
  let _presIx = null;
  function presIx() {
    const P = window.DESK_PRES || [];
    if (!_presIx || _presIx.P !== P) {
      const byCode = new Map();
      P.forEach((d) => { if (!byCode.has(d.code)) byCode.set(d.code, []); byCode.get(d.code).push(d); });
      _presIx = { P, byCode, byName: coIndex(P, (d) => d.company) };
    }
    return _presIx;
  }
  // management vs market expectations / said vs did (graded from the concall's analyst Q&A and last quarter's guidance)
  const EXV = { addressed: ["✔ Addressed", "up"], partly: ["~ Partly", ""], gap: ["✖ Gap", "dn"] };
  const DLV = { delivered: ["✔ Delivered", "up"], partly: ["~ Partly", ""], missed: ["✖ Missed", "dn"] };
  const exChip = (c) => c && c.ex && EXV[c.ex.v] ? `<span class="exc ${EXV[c.ex.v][1]}" title="Analysts pressed on: ${esc(c.ex.focus || "")} - ${esc(c.ex.line || "")}">${EXV[c.ex.v][0]}</span>` : "";
  const dlChip = (c) => c && c.dl && DLV[c.dl.v] ? `<span class="exc ${DLV[c.dl.v][1]}" title="${esc(c.dl.line || "")}">${DLV[c.dl.v][0]}</span>` : "";
  // the rating and its reasons, piece by piece
  const scoreParts = (c) => [
    ["Tone", { Positive: 3, Mixed: 2, Cautious: 1, Negative: 0 }[c.tone] ?? 1.5, 3],
    ["vs market", { addressed: 2, partly: 1, gap: 0 }[(c.ex || {}).v] ?? 1, 2],
    ["Said vs did", saidDid(c), 2],
    ["Guidance", { raised: 1, cut: -1, initiated: 0.5 }[((c.metrics || {}).guidance)] || 0, 1]];
  const scoreBadge = (c) => c.ex && c.ex.v ? `<span class="scb ${mgmtScore(c) >= 6 ? "up" : mgmtScore(c) < 4 ? "dn" : ""}" title="${esc(scoreParts(c).map(([k, v, m]) => `${k} ${v}/${m}`).join(" · "))}">${mgmtScore(c).toFixed(1)}/8</span>` : "";
  const scoreWhy = (c) => !(c.ex && c.ex.v) ? "" : `<div class="cx2"><b>Management rating ${mgmtScore(c).toFixed(1)}/8</b> <span class="m">= ${scoreParts(c).map(([k, v, m]) => `${k} ${v}/${m}`).join(" + ")}${c.dl && c.dl.v || ftTally(c) ? "" : " (said vs did: no comparable guidance, counted 1)"}</span>
      <div>${exChip(c)} <span class="m">Market wanted:</span> ${esc(c.ex.focus || "")} <span class="m">→ Management:</span> ${esc(c.ex.line || "")}</div>
      ${c.dl && c.dl.v ? `<div>${dlChip(c)} <span class="m">Said vs did:</span> ${esc(c.dl.line || "")}</div>` : ""}
      ${ftTally(c) ? `<div><span class="m">Follow-through on ${esc(ftTally(c))}</span></div>` : ""}</div>`;
  const mgmtScore = (c) => scoreParts(c).reduce((a, p) => a + p[1], 0);
  // said vs did = last quarter's guidance delivered + earlier events (orders, capex, approvals) followed through
  function saidDid(c) {
    const sc = [], dl = { delivered: 2, partly: 1, missed: 0 }[(c.dl || {}).v];
    if (dl != null) sc.push(dl);
    const f = c.ft || {}, n = (f.showed || 0) + (f.partly || 0) + (f.notyet || 0) + (f.reversed || 0);
    if (n) sc.push((2 * (f.showed || 0) + (f.partly || 0) + (f.notyet || 0)) / n);
    return sc.length ? Math.round(sc.reduce((a, b) => a + b, 0) / sc.length * 10) / 10 : 1;
  }
  const ftTally = (c) => { const f = c.ft || {}; const bits = [["showed", "showed up"], ["partly", "partly"], ["notyet", "not yet"], ["reversed", "went the other way"]].filter(([k]) => f[k]).map(([k, l]) => `${f[k]} ${l}`); return bits.length ? `earlier events: ${bits.join(", ")}` : ""; };

  // read-across: a big company's call signals something for smaller players (matched from their own concalls)
  const RA = () => window.DESK_RA || ((window.DESK_TRACK || {}).ra || []);
  const raDir = (r) => `<span class="exc ${r.dir === "tailwind" ? "up" : "dn"}">${r.dir === "tailwind" ? "▲ Tailwind" : "▼ Headwind"}</span>`;
  const raRet = (m, r) => m.ret == null ? "" : ` <span class="${m.ret - (r.nifty || 0) >= 0 ? "up" : "dn"}" title="since ${esc(r.date)}; Nifty ${r.nifty == null ? "n/a" : (r.nifty > 0 ? "+" : "") + r.nifty + "%"}">${m.ret > 0 ? "+" : ""}${m.ret}%</span>`;
  const raNote = (r) => `<div class="icn"><div class="t">${raDir(r)} <a href="#companies/${encodeURIComponent(r.src)}">${esc(r.src)}</a> <span class="m">(${esc(r.quarter)} call)</span>: ${esc(r.trend)}</div>
    <div class="m">Touches: ${esc(r.who)}${r.nifty != null ? ` · Nifty since ${esc(r.date.slice(5))}: ${r.nifty > 0 ? "+" : ""}${r.nifty}%` : ""}</div>
    <ul>${r.matches.slice(0, 6).map((m) => `<li><a href="#companies/${encodeURIComponent(m.company)}">${esc(m.company)}</a>${raRet(m, r)} <span class="m">- its own ${esc(m.q)} call: "${esc(m.why)}"</span></li>`).join("")}</ul></div>`;

  // a brokerage initiation note (read from the article; figures checked against it)
  function icNote(r, withCo) {
    const neg = /sell|reduce|underperform|underweight/i.test(r.rating || ""), pos = /buy|add|accumulate|outperform|overweight/i.test(r.rating || "");
    return `<div class="icn"><div class="t">${withCo && r.company ? `<a href="#companies/${encodeURIComponent(r.company)}">${esc(r.company)}</a> · ` : ""}${r.init ? `<span class="chip ini">Initiation</span> ` : ""}${!r.company ? `<b>${esc(r.sector)}</b> (sector report) · ` : ""}${esc(r.broker)}:
      <b class="${neg ? "dn" : pos ? "up" : ""}">${esc(r.rating || "rating n/a")}</b>${r.target ? `, target Rs ${fmt(Math.round(r.target))}` : ""}${r.upside ? ` (${r.upside > 0 ? "+" : ""}${r.upside}%)` : ""}</div>
      ${r.thesis && r.thesis.length ? `<ul>${r.thesis.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${r.numbers && r.numbers.length ? `<div class="m"><b>Estimates:</b> ${r.numbers.map(esc).join(" · ")}</div>` : ""}
      ${r.risks && r.risks.length ? `<div class="m"><b>Risks:</b> ${r.risks.map(esc).join(" · ")}</div>` : ""}
      ${r.picks && r.picks.length ? `<div class="m"><b>Picks:</b> ${r.picks.map(esc).join(" · ")}</div>` : ""}
      <div class="src">${esc(r.date)} · <a href="${esc(r.link)}" target="_blank" rel="noopener">article</a>${r.src === "headline" ? " · from the headline only" : ""}</div></div>`;
  }

  function deckFor(call) {
    const X = presIx();
    const t = new Date(call.date).getTime();
    let best = null, bd = 1e18;
    new Set([...(X.byCode.get(call.code) || []), ...X.byName.all(call.company)]).forEach((d) => {
      const dd = Math.abs(new Date(d.when).getTime() - t);
      if (dd < 61 * 864e5 && dd < bd) { best = d; bd = dd; }
    });
    return best;
  }
  function ctxOf(name) {
    const cc = window.DESK_CONCALLS || { calls: [] }, P = window.DESK_PRES || [], TK = (window.DESK_TRACK || {}).trackers || {};
    const call = cc.calls.filter((c) => sameCo(c.company, name)).sort((a, b) => (a.date < b.date ? 1 : -1))[0];
    const deck = call ? deckFor(call) || P.find((d) => d.code === call.code) : P.find((d) => sameCo(d.company, name));
    const res = (TK.results || []).find((r) => sameCo(r.company, name));
    const brk = (TK.calls || []).find((r) => sameCo(r.company, name));
    if (!call && !deck && !res && !brk) return null;
    return { name: call ? call.company : name, call, deck, res, brk };
  }
  // one compact line: "Concall Q2 FY27 · Positive · Deck · Results: PAT +29%"
  function ctxLine(name) {
    const x = ctxOf(name);
    if (!x) return "";
    const bits = [];
    if (x.call) bits.push(`<a href="#companies/${encodeURIComponent(x.call.company)}">concall ${esc(x.call.quarter)}</a>${x.call.tone ? ` <span class="tone ${esc(x.call.tone)}">${esc(x.call.tone)}</span>` : ""}`);
    if (x.res) bits.push(`results: ${resBrief(x.res)}`);
    if (x.brk) bits.push(`${esc(x.brk.broker)}: ${esc(x.brk.rating)}`);
    if (x.deck) bits.push(`<a href="${esc(x.deck.pdf)}" target="_blank" rel="noopener">deck</a>`);
    return `<div class="ctx"><b>${esc(name)}</b> · ${bits.join(" · ")}</div>`;
  }
  // richer block for the story popover
  function ctxCard(name) {
    const x = ctxOf(name);
    if (!x) return "";
    const c = x.call, m = c ? c.metrics || {} : {};
    const ks = c ? colsFor(c.sector).filter((k) => typeof m[k] === "number").slice(0, 4) : [];
    return `<div class="ctxc"><div><a href="#companies/${encodeURIComponent(x.name)}" data-go="#companies/${encodeURIComponent(x.name)}"><b>${esc(x.name)}</b></a>
        ${c ? `<span class="m"> · ${esc(c.sector)}</span>` : ""}</div>
      ${c ? `<div>Last concall <b>${esc(c.quarter)}</b>${c.tone ? ` <span class="tone ${esc(c.tone)}">${esc(c.tone)}</span>` : ""}${c.prev_tone && c.prev_tone !== c.tone ? ` <span class="m">(was ${esc(c.prev_tone)})</span>` : ""}
        ${ks.length ? `<div class="m">${ks.map((k) => `${esc(MET[k][0])} ${fmtM(m[k])}${MET[k][1].startsWith("%") || MET[k][1] === "%" ? "%" : " " + esc(MET[k][1])}`).join(" · ")}</div>` : ""}</div>` : ""}
      ${x.res ? `<div>Results ${esc(x.res.quarter)}: ${resBrief(x.res)}</div>` : ""}
      ${x.brk ? `<div>${esc(x.brk.broker)}: ${esc(x.brk.rating)}${x.brk.target ? ", target Rs " + fmt(Math.round(x.brk.target)) : ""} <span class="m">${esc(x.brk.date.slice(5))}</span></div>` : ""}
      <div class="m">${c ? `<a href="#companies/${encodeURIComponent(x.name)}" data-go="#companies/${encodeURIComponent(x.name)}">concall summary</a>` : ""}${c && x.deck ? " · " : ""}${x.deck ? `<a href="${esc(x.deck.pdf)}" target="_blank" rel="noopener">investor deck</a>` : ""}</div></div>`;
  }

  /* ------------------------------------------------------------ story popover */
  const pop = $("#pop"), popCard = $("#pop-card");
  async function openStory(id) {
    await loadCtx();
    const b = currentBrief;
    if (b && !b.stories.some((x) => x.id === Number(id))) await withTabs(b);
    const all = b ? b.stories.concat(...(b.tabs || []).map((t) => t.stories)) : [];
    const s = all.find((x) => x.id === Number(id));
    if (!s) return;
    const ex = (b.top || []).find((t) => t.id === s.id);
    if (s.sources.some((x) => !x.link)) {  // links come in a small file of their own
      window.DESK_LINKS = window.DESK_LINKS || {};
      if (!window.DESK_LINKS[b.date]) { try { await loadScript("data/links-" + b.date + ".js" + CCV, 10000); } catch (e) { /* names still show */ } }
      const L = (window.DESK_LINKS[b.date] || {})[s.id] || [];
      s.sources.forEach((x, i) => { if (!x.link && L[i]) x.link = L[i]; });
      expandLinks([s]);
    }
    popCard.innerHTML = `<button class="x" aria-label="Close">×</button>
      <h3>${esc(s.title)}</h3>
      <div style="margin:6px 0 10px">${s.imp ? sentChip(s.sent) + " &nbsp; " + impDots(s.imp) + " &nbsp; " : ""}<span class="m">${when(s.when)}</span></div>
      <div><span class="chip link" data-go="${s.imp ? "#sectors/" : "#tab/"}${encodeURIComponent(s.cat)}">${esc(s.cat)}</span>${
        s.companies.map((c) => `<span class="chip link" data-go="#companies/${encodeURIComponent(c)}">${esc(c)}</span>`).join("")}</div>
      ${s.desc ? `<p>${esc(s.desc)}</p>` : ""}
      ${s.companies.slice(0, 3).map(ctxCard).join("")}
      ${ex ? `<div class="explain card" style="padding:10px 14px;margin:10px 0">
        ${ex.context ? `<div class="row"><b>Context:</b> ${esc(ex.context)}</div>` : ""}
        ${ex.why ? `<div class="row"><b>Why it matters:</b> ${esc(ex.why)}</div>` : ""}
        ${ex.watch ? `<div class="row"><b>What to watch:</b> ${esc(ex.watch)}</div>` : ""}</div>` : ""}
      <div class="m">Covered by ${plural(s.outlets, "outlet")}:</div>
      <ul>${s.sources.map((x) => `<li>${x.link ? `<a href="${esc(x.link)}" target="_blank" rel="noopener">${esc(x.name)}</a>` : esc(x.name)}</li>`).join("")}</ul>`;
    pop.hidden = false;
  }
  pop.addEventListener("click", (e) => {
    if (e.target === pop || e.target.closest(".x")) pop.hidden = true;
    const g = e.target.closest("[data-go]");
    if (g) { pop.hidden = true; go(g.dataset.go); }
  });
  addEventListener("keydown", (e) => { if (e.key === "Escape") pop.hidden = true; });
  document.addEventListener("click", (e) => {
    const r = e.target.closest("a.r");
    if (r && r.dataset.id) { e.preventDefault(); openStory(r.dataset.id); return; }
    const t = e.target.closest("[data-story]");
    if (t) { openStory(t.dataset.story); return; }
    const g = e.target.closest("[data-go]");
    if (g && !pop.contains(g)) go(g.dataset.go);
  });

  function storyItem(s) {
    return `<li><div class="t" data-story="${s.id}">${esc(s.title)}</div>
      <div class="src">${sentChip(s.sent)} · ${impDots(s.imp)} · ${esc(s.sources.map((x) => x.name).filter((v, i, a) => a.indexOf(v) === i).join(", "))} · ${when(s.when)}</div></li>`;
  }

  /* ------------------------------------------------------------ pages */
  function dateNav(date) {
    const ds = dates(), i = ds.indexOf(date);
    const prev = i > 0 ? ds[i - 1] : null, next = i >= 0 && i < ds.length - 1 ? ds[i + 1] : null;
    return `<div class="filters">
      <button ${prev ? `data-go="#today/${prev}"` : "disabled"}>← Earlier</button>
      <select id="datesel">${ds.slice().reverse().map((d) => `<option value="${d}" ${d === date ? "selected" : ""}>${
        esc(IDX.briefs.find((b) => b.date === d).label)}</option>`).join("")}</select>
      <button ${next ? `data-go="#today/${next}"` : "disabled"}>Later →</button></div>`;
  }

  // global -> India: commodity moves that matter (data, flagged by rules) + world stories with a clear Indian read
  // analysis & deep dives: newsletters, analysts, sector outlooks (title, link, the model's own takeaway)
  async function readsData() {
    if (!window.DESK_READS) { try { await loadScript("data/reads.js" + CCV, 8000); } catch (e) { return []; } }
    return window.DESK_READS || [];
  }
  const KIND = { company: "Company", comparison: "Comparison", sector: "Sector", policy: "Policy", macro: "Macro", global: "Global", technical: "Technical", other: "Other" };
  function readRow(v, opts = {}) {
    return `<div class="rdx"><a class="rt" href="${esc(v.l)}" target="_blank" rel="noopener">${esc(v.t)}</a>
      <div class="rm"><span class="rk ${esc(v.k || "other")}">${esc(KIND[v.k] || "Other")}</span> ${esc(v.s)} · ${esc(v.d)}${v.r >= 5 ? ' · <span title="Deep, specific analysis">★ deep</span>' : ""}</div>
      ${v.x ? `<div class="rx">${esc(v.x)}</div>` : ""}
      ${!opts.noCos && (v.c || []).length ? `<div class="chips">${v.c.map((c) => `<span class="chip link" data-go="#companies/${encodeURIComponent(c)}">${esc(c)}</span>`).join("")}</div>` : ""}</div>`;
  }
  function readsCard(list, title, sub, more) {
    if (!list.length) return "";
    return `<div class="card"><h2>${title} <span class="m">${sub}</span></h2>${list.map((v) => readRow(v)).join("")}${more ? `<div class="m"><a href="${more}">more analysis →</a></div>` : ""}</div>`;
  }
  async function pageReads(arg) {
    const all = await readsData();
    const f = Object.assign({ k: "", sec: "", g: "", q: "", min: 3 }, store.get("readsF", {}));
    if (arg) f.sec = arg;
    const groups = [...new Set(all.map((v) => v.g))].sort();
    const secs = [...new Set(all.flatMap((v) => v.sec || []))].sort();
    const draw = () => {
      store.set("readsF", Object.assign({}, f, { sec: arg ? "" : f.sec }));
      const q = f.q.toLowerCase();
      const list = all.filter((v) => (!f.k || v.k === f.k) && (!f.sec || (v.sec || []).includes(f.sec)) && (!f.g || v.g === f.g) && (v.r || 0) >= f.min
        && (!q || (v.t + " " + (v.x || "") + " " + (v.c || []).join(" ") + " " + v.s).toLowerCase().includes(q)));
      $("#rlist").innerHTML = list.length ? list.slice(0, 150).map((v) => readRow(v)).join("") : empty("Nothing matches these filters.");
      $("#rcount").textContent = `${list.length} pieces`;
    };
    view.innerHTML = `<h1>Analysis & deep dives</h1>
      <div class="sub">Newsletters, independent analysts, deep-dive sections and sector outlooks - kept for 4 months, sorted by what they're about. The takeaways are written by Market Desk; open the link to read the piece. <span id="rcount" class="m"></span></div>
      <div class="card"><div class="chips" id="rk">${["", ...Object.keys(KIND)].map((k) => `<span class="chip link${f.k === k ? " on" : ""}" data-k="${k}">${k ? KIND[k] : "All"}</span>`).join("")}</div>
        <div class="filters" style="margin-top:8px">
          <select id="rsec"><option value="">All sectors</option>${secs.map((x) => `<option${x === f.sec ? " selected" : ""}>${esc(x)}</option>`).join("")}</select>
          <select id="rg"><option value="">All sources</option>${groups.map((x) => `<option${x === f.g ? " selected" : ""}>${esc(x)}</option>`).join("")}</select>
          <select id="rmin"><option value="3"${f.min == 3 ? " selected" : ""}>Worth reading</option><option value="4"${f.min == 4 ? " selected" : ""}>Substantive only</option><option value="5"${f.min == 5 ? " selected" : ""}>Deep dives only</option></select>
          <input id="rq" type="search" class="fq" placeholder="Search titles, takeaways, companies" value="${esc(f.q)}"></div></div>
      <div class="card" id="rlist"></div>`;
    $("#rk").onclick = (e) => { const c = e.target.closest("[data-k]"); if (!c) return; f.k = c.dataset.k; $("#rk").querySelectorAll(".chip").forEach((x) => x.classList.toggle("on", x === c)); draw(); };
    $("#rsec").onchange = (e) => { f.sec = e.target.value; draw(); };
    $("#rg").onchange = (e) => { f.g = e.target.value; draw(); };
    $("#rmin").onchange = (e) => { f.min = +e.target.value; draw(); };
    $("#rq").oninput = (e) => { f.q = e.target.value; draw(); };
    draw();
  }
  async function globalData() {
    if (!window.DESK_GLOBAL) { try { await loadScript("data/global.js" + CCV, 8000); } catch (e) { return null; } }
    return window.DESK_GLOBAL || null;
  }
  // LME base metals: price and warehouse stocks - falling stocks with rising prices = a tightening market
  function lmeCard(g) {
    const rows = (g && g.board) || [];
    if (!rows.length) return "";
    const pc = (v) => v == null ? '<span class="m">-</span>' : `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "+" : ""}${v.toFixed(1)}%</span>`;
    const read = (r) => { if (r.stk_mo == null || r.mo == null) return ""; const t = r.stk_mo < -10 && r.mo > 0 ? "tightening" : r.stk_mo > 10 && r.mo < 0 ? "loosening" : ""; return t ? `<b class="${t === "tightening" ? "up" : "down"}">${t}</b>` : ""; };
    return `<div class="card lme"><h2>LME base metals <span class="m">official cash price and LME warehouse stocks · ${esc((rows[0] || {}).d || "")} · stocks falling while prices rise = a tightening market</span></h2>
      <div class="tw"><table class="tt"><thead><tr><th>Metal</th><th>$/t</th><th>1 week</th><th>1 month</th><th>LME stocks (t)</th><th>stocks 1 wk</th><th>stocks 1 mo</th><th></th><th>In India: price up helps / costs</th></tr></thead><tbody>
      ${rows.map((r) => `<tr><td><b>${esc(r.name)}</b></td><td>${Math.round(r.px).toLocaleString("en-IN")}</td><td>${pc(r.wk)}</td><td>${pc(r.mo)}</td>
        <td>${r.stk != null ? Math.round(r.stk).toLocaleString("en-IN") : "-"}</td><td>${pc(r.stk_wk)}</td><td>${pc(r.stk_mo)}</td><td>${read(r)}</td>
        <td class="m">${r.gain ? `<span class="up">↑ ${esc(r.gain)}</span>` : ""}${r.gain && r.hurt ? "<br>" : ""}${r.hurt ? `<span class="down">↓ ${esc(r.hurt)}</span>` : ""}</td></tr>`).join("")}
      </tbody></table></div>${rows.some((r) => r.days < 25) ? `<div class="m">History builds up daily - weekly and monthly changes fill in as days are collected.</div>` : ""}</div>`;
  }
  function globalCard(g, b, byId) {
    const flags = ((g && g.flags) || []).slice(0, 6);
    const stories = (b.stories || []).filter((s) => s.india && (s.imp || 0) >= 3)
      .sort((x, y) => (y.imp || 0) - (x.imp || 0) || (y.outlets || 0) - (x.outlets || 0)).slice(0, 6);
    if (!flags.length && !stories.length) return "";
    return `<div class="card glc"><h2>Global → India <span class="m">only world moves with a clear read for Indian stocks · tap a story for sources</span></h2>
      ${flags.length ? `<div class="gchips">${flags.map((f) => `<div class="gchip ${f.tone === "+" ? "gp" : "gn2"}" title="${esc(f.read)}">
        <div><b>${esc(f.name)}</b> <span class="${f.tone === "+" ? "up" : "down"}">${esc(f.move)}</span></div><div class="gr">→ ${esc(f.read)}</div></div>`).join("")}</div>` : ""}
      ${stories.length ? `<div class="gnews">${stories.map((s) => {
        // the India read is a short list of who it touches, each ending in + or - ("Tata Steel+, APL Apollo-")
        const who = String(s.india).split(/[,;]/).map((x) => x.trim()).filter(Boolean).map((x) => {
          const sg = /\+\s*$/.test(x) ? "up" : /[-–]\s*$/.test(x) ? "down" : "";
          return `<span class="gw ${sg}">${sg === "up" ? "▲ " : sg === "down" ? "▼ " : ""}${esc(x.replace(/\s*[+\-–]\s*$/, ""))}</span>`; }).join("");
        return `<div class="gnw" data-story="${s.id}" title="${esc(s.title)}">
          <div class="gi">${esc(s.title)}</div><div class="gws">${who}</div><div class="gh">${esc(((s.sources || [])[0] || {}).name || "")}</div></div>`; }).join("")}</div>` : ""}
    </div>`;
  }
  // top 10 developments: the list for this brief's day (or the latest one before it)
  async function hlFor(date) {
    if (!window.DESK_HLIDX) { try { await loadScript("data/hlindex.js" + CCV, 8000); } catch (e) { return null; } }
    const days = (window.DESK_HLIDX || {}).days || [];
    const day = [...days].reverse().find((d) => d <= (date || "9999")) || days[days.length - 1];
    if (!day) return null;
    window.DESK_HL = window.DESK_HL || {};
    if (!window.DESK_HL[day]) { try { await loadScript("data/hl/" + day + ".js" + CCV, 8000); } catch (e) { return null; } }
    return window.DESK_HL[day] ? { day, items: window.DESK_HL[day], cal: (window.DESK_HLCAL || {})[day] || [], dropped: (window.DESK_HLDROP || {})[day] || [] } : null;
  }
  // what's coming: results due (with the peers' read), what companies said is due, decisions awaited
  function hlCal(cal) {
    if (!cal.length) return "";
    const coLink = (n) => `<a href="#companies/${encodeURIComponent(n)}">${esc(n)}</a>`;
    const day = (d) => d ? new Date(d + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "pending";
    const T = { results: ["Results", "cr"], due: ["Company", "cc"], decision: ["Govt", "cg"] };
    const rows = [...cal].sort((a, b) => (a.d || "9999").localeCompare(b.d || "9999")).map((x) => {
      const t = T[x.k] || T.due;
      const who = x.k === "decision" ? `<b>${esc(x.name)}</b>` : `<b>${coLink(x.name)}</b>`;
      const extra = x.k === "decision" && x.cos && x.cos.length ? ` (${x.cos.map(esc).join(", ")})` : "";
      return `<div class="cu" data-k="${esc(x.k)}"><span class="cud">${x.k === "due" && x.d ? "by " : ""}${day(x.d)}</span><span class="cut ${t[1]}">${t[0]}</span>
        <div class="cub">${who}${x.hot ? ' <span class="chip">on the radar</span>' : ""}<div class="m clamp2" title="${esc(x.t + extra)}">${esc(x.t)}${esc(extra)}</div></div></div>`;
    }).join("");
    const n = (k) => cal.filter((x) => x.k === k).length;
    return `<div class="card"><h2>Coming up <span class="m">the next triggers, by date - get ahead of them</span></h2>
      <div class="chips cuf">${[["", `All ${cal.length}`], ["results", `Results ${n("results")}`], ["due", `Company milestones ${n("due")}`], ["decision", `Govt decisions ${n("decision")}`]]
        .filter(([k, l]) => !k || n(k)).map(([k, l]) => `<span class="chip link${k ? "" : " on"}" data-cuf="${k}">${l}</span>`).join("")}</div>
      <div class="cup">${rows}</div></div>`;
  }
  // deep dives this week: tiles - what each piece argues, then where to read it
  function deepCard(list) {
    if (!list.length) return "";
    return `<div class="card"><h2>Deep dives this week <span class="m">analysts and newsletters worth your time · <a href="#reads">all analysis →</a></span></h2>
      <div class="ddg">${list.map((v) => `<div class="ddt"><div class="rm"><span class="rk ${esc(v.k || "other")}">${esc(KIND[v.k] || "Other")}</span> ${esc(v.s)} · ${esc(v.d.slice(5))}${v.r >= 5 ? " · ★" : ""}</div>
        <a class="rt" href="${esc(v.l)}" target="_blank" rel="noopener">${esc(v.t)}</a>
        ${v.x ? `<div class="rx clamp3" title="${esc(v.x)}">${esc(v.x)}</div>` : ""}
        ${(v.c || []).length ? `<div class="m">${v.c.slice(0, 3).map((c) => `<a href="#companies/${encodeURIComponent(c)}">${esc(c)}</a>`).join(" · ")}</div>` : ""}</div>`).join("")}</div></div>`;
  }
  function hlCard(hl) {
    const dir = { up: ["▲ upside", "pos"], down: ["▼ risk", "neg"], watch: ["● watch", "neu"] };
    const coLink = (n) => `<a href="#companies/${encodeURIComponent(n)}">${esc(n)}</a>`;
    return `<div class="card hlc"><h2>Top 10 developments <span class="m">threads where news, turning points, orders, results and concalls line up · ${esc(hl.day)}</span></h2>
      <div class="hlgrid">${hl.items.map((it, i) => { const d = dir[it.dir] || dir.watch; const ind = it.key.startsWith("IND|");
        return `<div class="hli"><div class="hlh"><span class="hln">${i + 1}</span><b>${ind ? esc(it.name) : coLink(it.name)}</b>
          <span class="hld ${d[1]}">${d[0]}</span>${it.days > 1 ? `<span class="chip">${it.days} days on the list</span>` : `<span class="chip">new</span>`}</div>
          <div class="hlt">${esc(it.head)}</div>
          ${it.stage || it.move != null ? `<div class="hlst">${it.stage ? `<span class="hlsg ${/^early/i.test(it.stage) ? "e" : /^late/i.test(it.stage) ? "l" : "b"}">${esc(it.stage.split(/\s+[-–]\s+/)[0])}</span> ${esc(it.stage.split(/\s+[-–]\s+/).slice(1).join(" - "))}` : ""}
            ${it.move != null ? `<span class="chip ${Math.abs(it.move) >= 12 ? "mvd" : "nmv"}">${it.move >= 12 ? `already moved ${it.move > 0 ? "+" : ""}${Math.round(it.move)}%` : it.move <= -12 ? `down ${Math.round(it.move)}%` : `price not moved yet (${it.move > 0 ? "+" : ""}${Math.round(it.move)}%)`} vs Nifty, 1 month</span>` : ""}</div>` : ""}
          ${it.cos && it.cos.length ? `<div class="m">${it.cos.map(coLink).join(" · ")}</div>` : ""}
          <ul class="hlth">${(it.thread || []).map((t) => { const m = t.match(/^(\d{4}-\d{2}-\d{2}):\s*(.*)$/); return `<li>${m ? `<span class="m">${esc(m[1].slice(5))}</span> ${esc(m[2])}` : esc(t)}</li>`; }).join("")}</ul>
          ${it.cooking ? `<div><span class="lbl">COOKING</span> ${esc(it.cooking)}</div>` : ""}
          <div class="m">${it.confirm ? `<span class="lbl">NEXT TRIGGER</span> ${esc(it.confirm)}` : ""}${it.risk ? ` &nbsp;<span class="lbl">RISK</span> ${esc(it.risk)}` : ""}</div></div>`; }).join("")}</div>
      ${hl.dropped && hl.dropped.length ? `<div class="m" style="margin-top:8px">Dropped since the last list: ${hl.dropped.map(esc).join(" · ")}</div>` : ""}</div>`;
  }
  async function pageToday(date) {
    if (!IDX.briefs.length) { view.innerHTML = empty("No news brief yet - it appears here after the first morning run."); return; }
    date = date || latest();
    // everything the page needs, fetched together rather than one after another
    const [b, hl, gl] = await Promise.all([getBrief(date), hlFor(date), globalData()]);
    if (window.DESK_READS === undefined) readsData().then(() => {  // 1 MB of saved reads: fill the card when it lands
      const d = view.querySelector("#deepbox");
      if (d && current === date) d.outerHTML = deepCard(deepOf(window.DESK_READS || []));
    });
    const rds = window.DESK_READS || [];
    current = date; currentBrief = b;
    const st = b.stats;
    const pos = b.sections.reduce((a, s) => a + s.pos, 0), neg = b.sections.reduce((a, s) => a + s.neg, 0);
    const mood = pos + neg ? Math.round((100 * pos) / (pos + neg)) : 50;
    const topSec = b.sections[0];
    const wl = watchlist();
    const wlStories = wl.length ? b.stories.filter((s) => wl.some((w) =>
      s.title.toLowerCase().includes(w.toLowerCase()) || s.companies.some((c) => sameCo(c, w) || c.toLowerCase().includes(w.toLowerCase())))) : [];
    const byId = Object.fromEntries(b.stories.map((s) => [s.id, s]));
    const top = (b.top || []).filter((t) => byId[t.id]);
    const wk = new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10);
    const deepOf = (xs) => xs.filter((v) => v.d >= wk && v.r >= 4).sort((a, b) => b.r - a.r || (a.d < b.d ? 1 : -1)).slice(0, 6);
    const deep = deepOf(rds);
    view.innerHTML = `
      <h1>Morning brief</h1>
      <div class="sub">${esc(b.label)} · last ${b.hours}h · ${fmt(st.articles)} articles from ${plural(st.sources, "source")} → ${plural(st.relevant, "market story")} · news up to ${esc(b.built.slice(11, 16))}${b.site_at && b.site_at !== b.built.slice(11, 16) ? ` · updated on the site ${esc(b.site_at)}` : ""}</div>
      ${dateNav(date)}
      ${b.big ? `<div class="card md bigcard"><h2>The big picture${b.bigFrom ? ` <span class="m">from the ${esc(b.bigFrom)} brief - today's is written once the AI is free</span>` : ""}</h2><div id="bigp">${b.big}</div></div>` : ""}
      ${top.length ? `<div class="card"><h2>Top stories, explained <span class="m">${top.length} that matter most today</span></h2><div class="xgrid" id="topx">${top.map((t) => {
        const s = byId[t.id];
        return `<div class="xs"><div class="t" data-story="${s.id}">${esc(s.title)}</div>
          <div class="xm">${sentChip(s.sent)} ${impDots(s.imp)} <span class="chip link" data-go="#sectors/${encodeURIComponent(s.cat)}">${esc(s.cat)}</span>
            <span class="src">${esc(s.sources.slice(0, 3).map((x) => x.name).join(", "))}${s.outlets > 3 ? " +" + (s.outlets - 3) : ""}</span></div>
          ${t.why ? `<p><b>Why it matters</b> ${esc(t.why)}</p>` : ""}
          ${t.watch ? `<p><b>Watch</b> ${esc(t.watch)}</p>` : ""}
          ${t.context ? `<p class="cx" title="Tap to read all"><b>Background</b> ${esc(t.context)}</p>` : ""}
          <div class="ctxs" data-cos="${esc(JSON.stringify(s.companies.slice(0, 3)))}"></div></div>`;
      }).join("")}</div></div>` : ""}
      <div class="card"><h2>Sector by sector <span class="m">tap a row for the full sector page</span></h2><div class="secs2">${b.sections.map((s) => `<div class="srow" data-go="#sectors/${encodeURIComponent(s.cat)}">
          <div><b>${esc(s.cat)}</b><div class="m">${s.ids.length} · ${s.pos}▲ ${s.neg}▼</div><span class="mb">${s.ids.length ? `<i style="width:${(100 * s.pos) / s.ids.length}%;background:var(--pos)"></i><i style="width:${(100 * s.neg) / s.ids.length}%;background:var(--neg)"></i>` : ""}</span></div>
          <div>${s.one ? `<div class="md sone">${s.one}</div>` : `<span class="m">-</span>`}</div></div>`).join("")}</div></div>
      <div id="wah"></div>
      ${globalCard(gl, b, byId)}
      ${hl ? hlCard(hl) : ""}
      ${window.DESK_READS === undefined ? `<div id="deepbox"></div>` : deepCard(deep)}
      ${wl.length ? `<div class="card"><h2>Your watchlist <span class="m">${esc(wl.join(", "))}</span></h2>${
        wlStories.length ? `<div id="wlf"></div>` : `<div class="m">No news on your watchlist in this brief.</div>`}</div>` : ""}
      <div class="tiles">
        <div class="tile"><div class="v">${fmt(st.relevant)}</div><div class="k">market stories</div></div>
        <div class="tile"><div class="v">${b.sections.length}</div><div class="k">sectors & topics in the news</div></div>
        <div class="tile"><div class="v" style="color:${mood >= 50 ? cssv("--pos") : cssv("--neg")}">${mood}%</div><div class="k">of sentiment-bearing stories positive (${pos}▲ ${neg}▼)</div></div>
        <div class="tile"><div class="v" style="font-size:18px">${esc(topSec ? topSec.cat : "-")}</div><div class="k">busiest sector (${topSec ? plural(topSec.ids.length, "story") : ""})</div></div>
      </div>
      <div class="grid g2">
        <div class="card"><h2>Sector mood <span class="m">stories by sentiment</span></h2>
          ${legend([["Negative", cssv("--neg")], ["Positive", cssv("--pos")]])}<div id="c-mood"></div><div id="t-mood"></div></div>
        <div class="card"><h2>News flow <span class="m">stories per day, busiest sectors</span></h2><div id="l-flow"></div><div id="c-flow"></div><div id="t-flow"></div></div>
      </div>
      <div class="card"><h2>Most-mentioned companies <span class="m">tap a bar for everything on the company</span></h2><div id="c-comp"></div><div id="t-comp"></div></div>
      ${b.failed && b.failed.length ? `<details class="card"><summary class="m" style="cursor:pointer">${plural(b.failed.length, "feed")} didn't load this time</summary>
        <ul class="list">${b.failed.map((f) => `<li>${esc(f.name)} <span class="src">(${esc(f.folder)}) - ${esc(f.error)}</span></li>`).join("")}</ul></details>` : ""}`;
    $("#datesel").onchange = (e) => go("#today/" + e.target.value);
    if ($("#wlf")) storyFeed($("#wlf"), wlStories, { page: 6, ph: "Search watchlist news" });
    clampBlock($("#topx"), 1100, "explained");
    view.querySelectorAll(".xs .cx").forEach((p) => { p.onclick = () => p.classList.toggle("open"); });
    getWA().then((W) => { const w = view.querySelector("#wah"); if (w && current === date) renderWeekAhead(w, (hl && hl.cal) || [], W); });
    // company context lines need every concall, deck and tracker (5 MB): fetched once the page is on screen
    const idle = (f) => (window.requestIdleCallback ? requestIdleCallback(f, { timeout: 3000 }) : setTimeout(f, 1500));
    idle(() => loadCtx().then(() => {
      if (current !== date || !view.querySelector("#wah")) return;  // the reader has moved on
      view.querySelectorAll(".ctxs").forEach((d) => { d.innerHTML = JSON.parse(d.dataset.cos).map(ctxLine).join(""); });
      // "Stocks in focus": company names open the company page, with the tone of their last concall
      const bp = $("#bigp");
      if (bp) bp.querySelectorAll("table tr td:first-child").forEach((td) => {
        const name = td.textContent.replace(/\*/g, "").trim();
        if (!name || td.querySelector("a")) return;
        const x = ctxOf(name);
        const known = x || b.stories.some((st2) => st2.companies.some((c) => sameCo(c, name)));
        if (!known) return;
        td.innerHTML = `<a href="#companies/${encodeURIComponent(x ? x.name : name)}">${esc(name)}</a>` +
          (x && x.call && x.call.tone ? `<div><span class="tone ${esc(x.call.tone)}" title="Tone of the last concall (${esc(x.call.quarter)})">concall: ${esc(x.call.tone)}</span></div>` : "");
      });
    }).catch(() => {}));

    const moodRows = b.sections.slice(0, 14).map((s) => ({ label: s.cat, pos: s.pos, neg: s.neg, neu: s.neu, total: s.ids.length,
      onclick: () => go("#sectors/" + encodeURIComponent(s.cat)) }));
    divergingChart($("#c-mood"), moodRows);
    $("#t-mood").innerHTML = tableView(["Sector", "Positive", "Negative", "Neutral"], moodRows.map((r) => [r.label, r.pos, r.neg, r.neu]));

    const hist = IDX.briefs.filter((x) => x.date <= date).slice(-14);
    if (hist.length < 2) {
      $("#c-flow").innerHTML = `<div class="m" style="padding:30px 0">The trend fills in after a few days of briefs.</div>`;
    } else {
      const totals = {};
      hist.forEach((x) => Object.entries(x.cats).forEach(([c, n]) => { totals[c] = (totals[c] || 0) + n; }));
      const topCats = Object.keys(totals).sort((a, c) => totals[c] - totals[a]).slice(0, 5);
      const colors = ["--s1", "--s2", "--s3", "--s4", "--s5"].map(cssv);
      const series = topCats.map((c, i) => ({ name: c, color: colors[i], values: hist.map((x) => x.cats[c] || 0) }));
      $("#l-flow").innerHTML = legend(series.map((se) => [se.name, se.color]));
      lineChart($("#c-flow"), hist.map((x) => x.date), series);
      $("#t-flow").innerHTML = tableView(["Date"].concat(topCats), hist.map((x, i) => [x.date].concat(series.map((se) => se.values[i]))));
    }

    const comp = {};
    b.stories.forEach((s) => s.companies.forEach((c) => { (comp[c] = comp[c] || []).push(s); }));
    const compRows = Object.entries(comp).sort((a, c) => c[1].length - a[1].length).slice(0, 10).map(([c, list]) => {
      const p = list.filter((s) => s.sent === "+").length, n = list.filter((s) => s.sent === "-").length;
      return { label: c, value: list.length, note: `${p}▲ ${n}▼`, onclick: () => go("#companies/" + encodeURIComponent(c)) };
    });
    if (compRows.length) {
      barChart($("#c-comp"), compRows, "story");
      $("#t-comp").innerHTML = tableView(["Company", "Stories"], compRows.map((r) => [r.label, r.value]));
    } else $("#c-comp").innerHTML = `<div class="m">No company-specific stories.</div>`;
  }

  /** A story list with search, filters, grouping of repeats and "show more" - used on every news page. */
  function storyFeed(host, stories, opts = {}) {
    const page = opts.page || 15, rated = stories.some((x) => x.imp);
    host.innerHTML = `<div class="filters"><input type="search" class="fq" placeholder="${esc(opts.ph || "Search these stories")}">
      ${rated ? `<select class="fs"><option value="">Any sentiment</option><option value="+">Positive</option><option value="-">Negative</option><option value="=">Neutral</option></select>
      <select class="fo"><option value="imp">Most important first</option><option value="new">Newest first</option></select>` : ""}</div>
      <ul class="list fl"></ul>`;
    let shown = page;
    const draw = () => {
      const q = host.querySelector(".fq").value.toLowerCase();
      const fs = rated ? host.querySelector(".fs").value : "", fo = rated ? host.querySelector(".fo").value : "new";
      const xs = stories.filter((x) => (!q || x.title.toLowerCase().includes(q)) && (!fs || x.sent === fs))
        .sort((a, b) => opts.keep ? 0 : (rated ? (fo === "imp" ? (b.imp || 0) - (a.imp || 0) || (b.outlets || 0) - (a.outlets || 0) : 0) : (b.outlets || 0) - (a.outlets || 0)) || (a.when < b.when ? 1 : -1));
      const groups = groupNews(xs.map((x) => ({ s: x })));
      host.querySelector(".fl").innerHTML = groups.slice(0, shown).map(({ x, more }) => {
        const s1 = x.s, srcs = s1.sources.map((y) => y.name).filter((v, i, a) => a.indexOf(v) === i);
        return `<li class="nl"><div class="t" data-story="${s1.id}">${esc(s1.title)}</div>
          <div class="src">${s1.imp ? sentChip(s1.sent) + " · " + impDots(s1.imp) + " · " : ""}${esc(srcs.slice(0, 3).join(", "))}${srcs.length > 3 ? ` +${srcs.length - 3}` : ""} · ${when(s1.when)}${
          more.length ? ` · <details class="sim"><summary>+${more.length} similar</summary>${more.map((m) => `<div class="t" data-story="${m.s.id}">${esc(m.s.title)}</div>`).join("")}</details>` : ""}</div></li>`;
      }).join("") + (groups.length > shown ? `<li><button class="fmore">Show ${Math.min(page * 2, groups.length - shown)} more${groups.length - shown > page * 2 ? ` (${groups.length - shown} left)` : ""}</button></li>` : "")
        || `<li class="m">Nothing matches.</li>`;
      const mb = host.querySelector(".fmore");
      if (mb) mb.onclick = () => { shown += page * 2; draw(); };
    };
    host.querySelector(".fq").oninput = () => { shown = page; draw(); };
    if (rated) { host.querySelector(".fs").onchange = draw; host.querySelector(".fo").onchange = draw; }
    draw();
  }
  /** Show the first part of a long block, with one tap to see the rest (and to fold it back). */
  function clampBlock(el, px, key) {
    if (!el || el.scrollHeight <= px + 120) return;
    // remembered per section: once you choose "Show all", it stays open on every visit until you tap "Show less"
    const k = "open-" + (key || el.id || "block");
    const btn = document.createElement("button"); btn.className = "unclamp";
    const set = (open, save) => {
      el.classList.toggle("clamped", !open);
      el.style.maxHeight = open ? "none" : px + "px";
      btn.textContent = open ? "Show less ▴" : "Show all ▾";
      if (save) store.set(k, open);
    };
    btn.onclick = () => { const open = el.classList.contains("clamped"); set(open, true); if (!open) el.scrollIntoView({ block: "nearest" }); };
    el.after(btn);
    set(!!store.get(k, false), false);
  }
  /** Turn the h3 sections of a write-up into fold-outs; sections matching `keepOpen` stay open. */
  function foldSections(root, keepOpen) {
    root.querySelectorAll("h2, h3").forEach((h) => {
      const d = document.createElement("details"); d.className = "fold";
      if (keepOpen.test(h.textContent)) d.open = true;
      const sm = document.createElement("summary"); sm.textContent = h.textContent; d.appendChild(sm);
      let n = h.nextSibling;
      while (n && !(n.nodeType === 1 && /^H[23]$/.test(n.tagName))) { const nx = n.nextSibling; d.appendChild(n); n = nx; }
      h.replaceWith(d);
    });
  }
  const marketLine = (sector) => {
    const M = ((window.DESK_TRACK || {}).markets || {}).series || [];
    const se = M.find((x) => x.group === "India indices" && x.note === sector);
    if (!se || se.pts.length < 25) return "";
    const l = se.pts[se.pts.length - 1][1], m1 = se.pts[Math.max(0, se.pts.length - 22)][1], d1 = se.pts[se.pts.length - 2][1];
    return `<a class="mline" href="#markets">${esc(se.name)} ${spark(se.pts.slice(-66).map((p) => p[1]), cssv(l >= m1 ? "--pos" : "--neg"), 80, 20)}
      <span class="${pctCls(l / d1 - 1)}">${pct((l / d1 - 1) * 100)} 1D</span> · <span class="${pctCls(l / m1 - 1)}">${pct((l / m1 - 1) * 100)} 1M</span></a>`;
  };

  async function pageSectors(cat) {
    if (!IDX.briefs.length) { view.innerHTML = empty("No news brief yet."); return; }
    const [b] = await Promise.all([currentBrief || getBrief(current || latest()), loadCtx(), readsData()]);
    currentBrief = b; current = b.date;
    const sec = b.sections.find((s) => s.cat === cat) || b.sections[0];
    if (!sec) { view.innerHTML = empty("No sectors in this brief."); return; }
    const byId = Object.fromEntries(b.stories.map((s) => [s.id, s]));
    const cc = await getConcalls();
    const ov = cc.overviews.filter((o) => o.sector === sec.cat && !o.ind).sort((a, c) => (a.quarter < c.quarter ? 1 : -1))[0];
    const icCut = new Date(Date.now() - 90 * 864e5).toISOString().slice(0, 10);
    const secIc = ((window.DESK_TRACK || {}).ic || []).filter((r) => r.sector === sec.cat && r.date >= icCut);
    const calls = cc.calls.filter((c) => c.sector === sec.cat).sort((a, c) => (a.date < c.date ? 1 : -1))
      .filter((c, i, all) => all.findIndex((x) => x.code === c.code) === i);
    const T = (window.DESK_TRACK || {}).trackers || {};
    const res = (T.results || []).filter((r) => r.sector === sec.cat);
    const oldNav = $(".secnav"), keep = oldNav ? [oldNav.scrollTop, oldNav.scrollLeft] : null;
    const at = b.sections.indexOf(sec), prev = b.sections[at - 1], next = b.sections[at + 1];
    const stepLink = (s, dir) => s ? `<a class="secstep" href="#sectors/${encodeURIComponent(s.cat)}">${dir < 0 ? "‹ " : ""}${esc(s.cat)}${dir > 0 ? " ›" : ""}</a>` : "<span></span>";
    view.innerHTML = `<h1>Sectors</h1><div class="sub">${esc(b.label)} · <a href="#today/${b.date}">back to the brief</a> · <span class="m">← → keys or swipe to move between sectors</span></div>
      <div class="side">
        <div class="card secnav">${b.sections.map((s) => `<a href="#sectors/${encodeURIComponent(s.cat)}" class="${s.cat === sec.cat ? "on" : ""}">
          <span>${esc(s.cat)}</span><span class="m">${s.ids.length}</span></a>`).join("")}</div>
        <div>
          <div class="card md"><h2 class="sech">${esc(sec.cat)} <span class="m">${plural(sec.ids.length, "story")} · ${sec.pos}▲ ${sec.neg}▼ ${sec.neu}•</span>
            <span class="secarr">${prev ? `<a href="#sectors/${encodeURIComponent(prev.cat)}" title="${esc(prev.cat)}">‹</a>` : ""}${next ? `<a href="#sectors/${encodeURIComponent(next.cat)}" title="${esc(next.cat)}">›</a>` : ""}</span></h2>
            ${marketLine(sec.cat)}
            ${sec.one ? `<p><b>${sec.one}</b></p>` : ""}<div id="sw">${sec.html || `<p class="m">Too few stories today for a write-up - see the list below.</p>`}</div></div>
          ${secIc.length ? `<div class="card"><h2>Broker research <span class="m">${esc(sec.cat)} · initiations and research notes, last 90 days</span></h2>${secIc.slice(0, 6).map((r) => icNote(r, true)).join("")}</div>` : ""}
          ${ov || calls.length || res.length ? `<div class="card"><h2>What managements said <span class="m">concalls${res.length ? " & results" : ""} in this sector</span></h2>
            ${ov ? `<div class="md"><div class="m">Sector overview · ${esc(ov.quarter)} · ${ov.companies.length} companies${ov.draft ? ' · quick draft, full version coming' : ''}</div>${await ovHtml(ov)}</div>` : ""}
            ${calls.length ? `<div class="chips">${calls.slice(0, 30).map((c) => `<span class="chip link" data-go="#companies/${encodeURIComponent(c.company)}">${esc(c.company)}${c.tone ? ` <span class="tone ${esc(c.tone)}">${esc(c.tone)}</span>` : ""}</span>`).join("")}${calls.length > 30 ? `<a class="chip link" href="#concalls/${encodeURIComponent(sec.cat)}">all ${calls.length} →</a>` : ""}</div>` : ""}
            ${res.length ? `<div class="m" style="margin-top:8px">Results this season: ${res.slice(0, 12).map((r) => `<a href="#companies/${encodeURIComponent(r.company)}">${esc(r.company)}</a> <span class="${pctCls(r.pat_yoy)}">${pct(r.pat_yoy)}</span>`).join(" · ")}${res.length > 12 ? ` · <a href="#trackers/results">all →</a>` : ""}</div>` : ""}</div>` : ""}
          ${readsCard((await readsData()).filter((v) => (v.sec || []).includes(sec.cat) && v.r >= 3).slice(0, 5), "Worth reading", esc(sec.cat) + " · analysis, last 4 months", "#reads/" + encodeURIComponent(sec.cat))}
          <div class="card"><h2>Stories</h2><div id="sl"></div></div>
          <div class="secsteps">${stepLink(prev, -1)}${stepLink(next, 1)}</div>
        </div></div>`;
    storyFeed($("#sl"), sec.ids.map((i) => byId[i]).filter(Boolean), { ph: "Search " + sec.cat + " stories" });
    // the list keeps its place; the chosen sector stays in view; the page opens at the sector's top
    const nav = $(".secnav"), on = nav.querySelector("a.on");
    if (keep) { nav.scrollTop = keep[0]; nav.scrollLeft = keep[1]; }
    if (on) {
      if (on.offsetTop < nav.scrollTop || on.offsetTop + on.offsetHeight > nav.scrollTop + nav.clientHeight)
        nav.scrollTop = on.offsetTop - nav.clientHeight / 2;
      if (on.offsetLeft < nav.scrollLeft || on.offsetLeft + on.offsetWidth > nav.scrollLeft + nav.clientWidth)
        nav.scrollLeft = on.offsetLeft - 20;
    }
    if (!keep) scrollTo(0, 0);  // arriving from another page
    else {
      const narrow = innerWidth <= 900, top = (narrow ? nav : nav.nextElementSibling).getBoundingClientRect().top + scrollY - 70;
      if (scrollY > top || !narrow) scrollTo(0, Math.max(0, top));
    }
    secMove = (d) => { const t = b.sections[at + d]; if (t) go("#sectors/" + encodeURIComponent(t.cat)); };
  }
  let secMove = null;
  addEventListener("keydown", (e) => {
    if (!secMove || !location.hash.startsWith("#sectors") || e.altKey || e.ctrlKey || e.metaKey) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test((e.target || {}).tagName || "")) return;
    if (e.key === "ArrowRight") secMove(1); else if (e.key === "ArrowLeft") secMove(-1);
  });
  // a clear sideways swipe on the sector content moves to the next / previous sector
  let swX = null, swY = null;
  addEventListener("touchstart", (e) => { const t = e.touches[0]; swX = t.clientX; swY = t.clientY; }, { passive: true });
  addEventListener("touchend", (e) => {
    if (swX == null || !secMove || !location.hash.startsWith("#sectors")) return;
    const t = e.changedTouches[0], dx = t.clientX - swX, dy = t.clientY - swY;
    const inNav = e.target.closest && (e.target.closest(".secnav") || e.target.closest("table") || e.target.closest(".xgrid"));
    swX = null;
    if (!inNav && Math.abs(dx) > 90 && Math.abs(dx) > 2.5 * Math.abs(dy)) secMove(dx < 0 ? 1 : -1);
  }, { passive: true });

  // repeat headlines (same story from several outlets / days) -> one line with "+n similar"
  function groupNews(items) {
    const words = (t) => new Set(t.toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter((w) => w.length > 3));
    const groups = [];
    items.forEach((x) => {
      const w = words(x.s.title);
      const g = groups.find((gr) => { let n = 0; w.forEach((v) => { if (gr.w.has(v)) n++; }); return n / Math.max(1, Math.min(w.size, gr.w.size)) >= 0.5; });
      if (g) { g.more.push(x); w.forEach((v) => g.w.add(v)); } else groups.push({ x, w, more: [] });
    });
    return groups;
  }
  const firstLine = (html) => {
    const d = document.createElement("div"); d.innerHTML = html || "";
    const el1 = d.querySelector("li, p");
    const t = (el1 ? el1.textContent : d.textContent).trim();
    return t.length > 260 ? t.slice(0, 257) + "…" : t;
  };

  async function pageCompanies(name) {
    const [cc] = await Promise.all([getConcalls(), loadCtx(), readsData(),
      window.DESK_CONEWS ? null : loadScript("data/conews.js").catch(() => { window.DESK_CONEWS = {}; })]);
    window.DESK_CONEWS = window.DESK_CONEWS || {};
    const P = window.DESK_PRES || [], TK = (window.DESK_TRACK || {}).trackers || {};
    const briefs = IDX.briefs.slice(-7).map((x) => ({ date: x.date }));
    const mentions = {}, mIdx = coIndex([], null);
    const mKey = (c) => { let k = mIdx.first(c); if (k === undefined) { k = c; mIdx.add(c, c); mentions[c] = mentions[c] || []; } return k; };
    Object.entries(window.DESK_CONEWS).forEach(([c, list]) => {
      const k = mKey(c);
      list.forEach((m) => mentions[k].push({ s: { id: m.id, title: m.t, sent: m.s, imp: m.i, when: m.w, cat: m.c }, date: m.d }));
    });
    cc.calls.forEach((c) => mKey(c.company));
    const known = new Set(cc.calls.map((c) => c.code));
    P.forEach((d) => { if (!known.has(d.code)) mKey(d.company); });
    const callIdx = coIndex(cc.calls, (c) => c.company);
    const presByName = coIndex(P, (d) => d.company), presByCode = new Map();
    P.forEach((d) => { if (!presByCode.has(d.code)) presByCode.set(d.code, d); });
    const resIdx = coIndex(TK.results || [], (r) => r.company);
    const DIRL = await getDir();
    const dirByCode = new Map(DIRL.map((x) => [x[0], x]));
    const dirIdx = new Map(DIRL.map((x) => [norm(x[1]), x]));
    const dirFor = (n) => {
      const k0 = norm(n), k = ALIAS[k0] || k0;
      if (dirIdx.has(k)) return dirIdx.get(k);
      for (const t of GENERIC_TAIL) if (dirIdx.has(k + t)) return dirIdx.get(k + t);
      return null;
    };
    const latestCall = (n) => callIdx.all(n).sort((a, c) => (a.date < c.date ? 1 : -1))[0];

    if (!name) {
      const BSI = await getBsIdx();
      // every listed company is in the list, even before we have anything on it
      const have = new Set([...cc.calls.map((c) => c.code), ...P.map((d) => d.code)]);
      const keyNames = Object.keys(mentions);
      const taken = new Set(keyNames.map((k) => (dirFor(k) || [null])[0]).filter(Boolean));
      DIRL.forEach((x) => { if (!have.has(x[0]) && !taken.has(x[0])) mentions[x[1]] = mentions[x[1]] || []; });
      const rows = Object.keys(mentions).map((n) => {
        const m = mentions[n], call = latestCall(n);
        const deck = call ? deckFor(call) || presByCode.get(call.code) : presByName.first(n);
        const res = resIdx.first(n);
        return { n, m: m.length, pos: m.filter((x) => x.s.sent === "+").length, neg: m.filter((x) => x.s.sent === "-").length,
          story: (() => { const cd = call ? call.code : deck ? deck.code : (dirFor(n) || [])[0]; return cd && BSI.have[cd] ? BSI.have[cd] : null; })(),
          call, deck, res, sector: call ? call.sector : (deck && deck.sector) || (res && res.sector) || (dirFor(n) || [0, 0, ""])[2] || "" };
      });
      const secs = [...new Set(rows.map((r) => r.sector).filter(Boolean))].sort();
      const st = store.get("colist", { q: "", sec: "", sort: "news", has: "" });
      const BM = BSI.meta || {};
      view.innerHTML = `<h1>Companies</h1><div class="sub">${plural(rows.length, "company")} - every company listed on BSE · news from the last ${plural(briefs.length, "brief")}, concall summaries, decks and results in one row each</div>
        ${BM.total ? `<div class="card prog"><b>The story so far:</b> ${BM.done || 0} of ${BM.total} concall companies written
          <span class="progbar"><i style="width:${Math.round((100 * (BM.done || 0)) / BM.total)}%"></i></span>
          <span class="m">${BM.per_day ? `about ${BM.per_day} written a day${BM.redo ? ` - half go to new companies, half to updating ${plural(BM.redo, "older story")} (new concall, refresh, turnaround section)` : ""} · the rest in ~${Math.ceil((BM.total - (BM.done || 0)) / (BM.new_per_day || BM.per_day))} days` : `up to ${BM.per_update || 6} more each update`}${BM.next && BM.next.length ? " · next: " + BM.next.slice(0, 6).map(esc).join(", ") + (BM.next.length > 6 ? "…" : "") : ""}</span></div>` : ""}
        <div class="filters"><input type="search" id="cq" placeholder="Search a company" value="${esc(st.q)}">
          <select id="cs"><option value="">All sectors</option>${secs.map((x) => `<option ${x === st.sec ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
          <select id="ch"><option value="">All listed companies</option><option value="data" ${st.has === "data" ? "selected" : ""}>With anything on file</option><option value="call" ${st.has === "call" ? "selected" : ""}>With a concall summary</option>
            <option value="deck" ${st.has === "deck" ? "selected" : ""}>With an investor deck</option>
            <option value="story" ${st.has === "story" ? "selected" : ""}>With "the story so far"</option><option value="res" ${st.has === "res" ? "selected" : ""}>With results this season</option></select>
          <select id="co"><option value="news">Most in the news</option><option value="az" ${st.sort === "az" ? "selected" : ""}>A–Z</option>
            <option value="pos" ${st.sort === "pos" ? "selected" : ""}>Most positive news</option><option value="neg" ${st.sort === "neg" ? "selected" : ""}>Most negative news</option>
            <option value="call" ${st.sort === "call" ? "selected" : ""}>Latest concall first</option>
            <option value="story" ${st.sort === "story" ? "selected" : ""}>Latest story first</option></select><button id="coclr" class="clr" hidden>✕ Clear filters</button></div>
        <div class="card tw"><table class="tt co" id="cl"></table></div>`;
      const draw = () => {
        Object.assign(st, { q: $("#cq").value, sec: $("#cs").value, has: $("#ch").value, sort: $("#co").value }); store.set("colist", st);
        $("#coclr").hidden = !(st.q || st.sec || st.has);
        const q = st.q.toLowerCase();
        const score = (r) => (r.call ? 4 : 0) + (r.deck ? 2 : 0) + (r.res ? 1 : 0);
        const sorters = { news: (a, b) => b.m - a.m || score(b) - score(a) || a.n.localeCompare(b.n), az: (a, b) => a.n.localeCompare(b.n), pos: (a, b) => b.pos - a.pos || b.m - a.m,
          neg: (a, b) => b.neg - a.neg || b.m - a.m, call: (a, b) => ((b.call ? b.call.date : "") > (a.call ? a.call.date : "") ? 1 : -1),
          story: (a, b) => (b.story || "").localeCompare(a.story || "") || b.m - a.m || a.n.localeCompare(b.n) };
        const list = rows.filter((r) => (!q || r.n.toLowerCase().includes(q)) && (!st.sec || r.sector === st.sec)
          && (!st.has || (st.has === "data" ? (r.m || r.call || r.deck || r.res) : st.has === "call" ? r.call : st.has === "deck" ? r.deck : st.has === "story" ? r.story : r.res))).sort(sorters[st.sort] || sorters.news);
        const bar = (r) => r.m ? `<span class="mb" title="${r.pos} positive, ${r.neg} negative, ${r.m - r.pos - r.neg} neutral"><i style="width:${(100 * r.pos) / r.m}%;background:var(--pos)"></i><i style="width:${(100 * r.neg) / r.m}%;background:var(--neg)"></i></span>` : "";
        $("#cl").innerHTML = `<tr><th>Company</th><th>News</th><th>Concall</th><th>Mgmt rating</th><th>Results</th><th>Deck</th><th class="sortable" id="thstory" title="Latest story first">Story ${st.sort === "story" ? "▼" : "⇅"}</th></tr>` + list.slice(0, shown).map((r) => `<tr>
          <td><a href="#companies/${encodeURIComponent(r.n)}">${isWatch(r.n) ? "★ " : ""}${esc(r.n)}</a><div class="m">${esc(r.sector || "")}</div></td>
          <td>${r.m ? `${r.m} ${bar(r)}` : `<span class="m">–</span>`}</td>
          <td>${r.call ? `${esc(r.call.quarter)} ${r.call.tone ? `<span class="tone ${esc(r.call.tone)}">${esc(r.call.tone)}</span>` : ""}` : `<span class="m">–</span>`}</td>
          <td>${r.call && r.call.ex && r.call.ex.v ? `${scoreBadge(r.call)} ${exChip(r.call)}<div class="m exl">Market wanted: ${esc(r.call.ex.focus || "")}</div>` : `<span class="m">–</span>`}</td>
          <td>${r.res ? resBrief(r.res) : `<span class="m">–</span>`}</td>
          <td>${r.deck ? `<a href="${esc(r.deck.pdf)}" target="_blank" rel="noopener">PDF</a>${r.deck.one ? " ✦" : ""}` : `<span class="m">–</span>`}</td>
          <td>${r.story ? `<a href="#companies/${encodeURIComponent(r.n)}">✓ ${esc(new Date(r.story + "T00:00").toLocaleDateString("en-IN", { day: "2-digit", month: "short" }))}</a>` : `<span class="m">–</span>`}</td></tr>`).join("")
          + (list.length ? "" : `<tr><td colspan="7" class="m">No match.</td></tr>`)
          + (list.length > shown ? `<tr><td colspan="7"><button id="cmore">Show ${Math.min(100, list.length - shown)} more of ${list.length - shown}</button></td></tr>` : "");
        const mb = $("#cmore"); if (mb) mb.onclick = () => { shown += 100; draw(); };
        const ths = $("#thstory"); if (ths) ths.onclick = () => { $("#co").value = st.sort === "story" ? "call" : "story"; draw(); };
      };
      let shown = 60;
      $("#coclr").onclick = () => { ["cq", "cs", "ch"].forEach((id) => { $("#" + id).value = ""; }); shown = 60; draw(); };
      ["cq", "cs", "ch", "co"].forEach((id) => $("#" + id).addEventListener(id === "cq" ? "input" : "change", () => { shown = 60; draw(); })); draw();
      return;
    }

    const key = mIdx.first(name) || name;
    const dirE = dirFor(key);
    const seenT = new Set();
    const items = (mentions[key] || []).sort((a, c) => (a.s.when < c.s.when ? 1 : -1))
      .filter((x) => { const k = x.s.title.toLowerCase().replace(/\W+/g, ""); if (seenT.has(k)) return false; seenT.add(k); return true; });
    const groups = groupNews(items);
    const call = latestCall(name);
    const tk = ["results", "orders", "calls", "pivots"].map((k) => (TK[k] || []).filter((r) => sameCo(r.company, name)));
    const decks = P.filter((d) => sameCo(d.company, name) || (call && d.code === call.code)).slice(0, 6);
    const nextRes = (TK.calendar || []).find((r) => (sameCo(r.company, name) || (call && r.code === call.code)) && r.when >= new Date().toISOString().slice(0, 10));
    const sector = call ? call.sector : (decks[0] && decks[0].sector) || (dirE && dirE[2]) || (items[0] ? items[0].s.cat : "");
    const pz = items.filter((x) => x.s.sent === "+").length, nz = items.filter((x) => x.s.sent === "-").length;
    const res = tk[0][0], brk = tk[2][0], ord = tk[1][0];
    const chips = [
      call && call.tone ? `<span class="chip">Concall ${esc(call.quarter)}: <span class="tone ${esc(call.tone)}">${esc(call.tone)}</span>${call.prev_tone && call.prev_tone !== call.tone ? ` <span class="m">was ${esc(call.prev_tone)}</span>` : ""}</span>` : "",
      res ? `<span class="chip">Results ${esc(res.quarter)}:${res.rev_yoy != null ? ` revenue <span class="${pctCls(res.rev_yoy)}">${pct(res.rev_yoy)}</span>` : ""}${res.rev_yoy != null && res.pat_yoy != null ? " ·" : ""}${res.pat_yoy != null ? ` profit <span class="${pctCls(res.pat_yoy)}">${pct(res.pat_yoy)}</span>` : ""}</span>` : "",
      brk ? `<span class="chip">${esc(brk.broker)}: ${esc(brk.rating)}${brk.target ? " · Rs " + fmt(Math.round(brk.target)) : ""}${tk[2].length > 1 ? ` <span class="m">+${tk[2].length - 1} more</span>` : ""}</span>` : "",
      ord ? `<span class="chip">Order${ord.value ? " Rs " + fmtM(ord.value) + " cr" : ""}${ord.client ? " · " + esc(ord.client) : ""}</span>` : "",
      nextRes ? `<span class="chip">Results due ${esc(new Date(nextRes.when + "T00:00").toLocaleDateString("en-IN", { day: "2-digit", month: "short" }))}</span>` : "",
      items.length ? `<span class="chip">News: ${pz}▲ ${nz}▼ of ${items.length}</span>` : "",
    ].filter(Boolean).join("");
    // key figures: concall metrics, else the results tracker
    let figs = "";
    if (call && Object.keys(call.metrics || {}).length) figs = keyFigures(call);
    else if (res) figs = `<div class="tiles" style="margin:6px 0">${[["Revenue", res.revenue, "Rs cr"], ["Revenue growth", res.rev_yoy, "% YoY"], ["Net profit", res.profit, "Rs cr"], ["Profit growth", res.pat_yoy, "% YoY"]]
      .filter((x) => x[1] != null).map((x) => `<div class="tile"><div class="v" style="font-size:19px">${fmtM(x[1])}</div><div class="k">${x[0]} · ${x[2]}</div></div>`).join("")}</div>`;
    const deckSum = decks.find((d) => d.one || d.k);
    view.innerHTML = `<div class="cohead"><h1>${esc(key)} <button class="star" id="costar" title="Add to / remove from your watchlist">${isWatch(key) ? "★ On watchlist" : "☆ Watch"}</button></h1>
        <div class="sub"><a href="#companies">All companies</a>${sector ? ` · <a href="#sectors/${encodeURIComponent(sector)}">${esc(sector)}</a>` : ""}${call && call.ind ? ` › <a href="#concalls/${encodeURIComponent(sector)}">${esc(call.ind)}</a>` : ""}${call ? ` · <a href="#peers/${encodeURIComponent(call.sector)}">peers</a> · <a href="${esc(call.pdf)}" target="_blank" rel="noopener">transcript</a>` : ""}${decks[0] ? ` · <a href="${esc(decks[0].pdf)}" target="_blank" rel="noopener">latest deck</a>` : ""}${(call || decks[0] || dirE) ? ` · <a href="${screenerLink(call ? call.code : decks[0] ? decks[0].code : dirE[0])}" target="_blank" rel="noopener">Screener</a>` : ""}</div>
        ${chips ? `<div class="chips">${chips}</div>` : ""}${figs}</div>
      <div id="cobody"></div>`;
    $("#costar").onclick = () => {
      const on = isWatch(key);
      store.set("watchlist", on ? watchlist().filter((w) => !(sameCo(key, w) || key.toLowerCase().includes(w.toLowerCase()))) : watchlist().concat([key]));
      $("#costar").textContent = on ? "☆ Watch" : "★ On watchlist";
    };
    const newsLine = (g) => `<li class="nl"><div class="t" data-story-date="${g.x.date}" data-sid="${g.x.s.id}">${esc(g.x.s.title)}</div>
        <div class="src">${sentChip(g.x.s.sent)} · ${impDots(g.x.s.imp)} · ${when(g.x.s.when)}${g.more.length ? ` · <details class="sim"><summary>+${g.more.length} similar</summary>${g.more.map((m) => `<div class="t" data-story-date="${m.date}" data-sid="${m.s.id}">${esc(m.s.title)}</div>`).join("")}</details>` : ""}</div></li>`;
    const deckBlock = (d, open) => `<details class="sum" ${open ? "open" : ""}><summary><span class="n">${esc((d.title || "Investor presentation").slice(0, 110))}</span><span class="m">${when(d.when)}</span>
        <span class="r2">${d.one ? `<span class="badge">summary</span>` : d.scan ? `<span class="badge w" title="Image-only slides - no text for the AI to read">images only</span>` : ""}</span></summary>
        <div class="b md">${d.one ? `<p><b>${esc(d.one)}</b></p>` : ""}${deckBody(d)}
        <p><a href="${esc(d.pdf)}" target="_blank" rel="noopener">Open the deck (PDF)</a></p></div></details>`;
    const trackerList = () => `${tk[3].length ? `<div class="pvg" style="margin-bottom:6px">${tk[3].map((r) => pivotLine(r, false)).join("")}</div>` : ""}<ul class="list">
        ${tk[0].map((r) => `<li><div class="t">Results ${esc(r.quarter)}: revenue ${r.revenue == null ? "–" : "Rs " + fmtM(r.revenue) + " cr"} (<span class="${pctCls(r.rev_yoy)}">${pct(r.rev_yoy)}</span>), net profit ${r.profit == null ? "–" : "Rs " + fmtM(r.profit) + " cr"} (<span class="${pctCls(r.pat_yoy)}">${pct(r.pat_yoy)}</span>)${r.read ? " · " + esc(r.read) : ""}</div><div class="src">${esc(r.date)} · <a href="${esc(r.link)}" target="_blank" rel="noopener">source</a></div></li>`).join("")}
        ${tk[1].map((r) => `<li><div class="t">Order: ${r.value == null ? "" : "Rs " + fmtM(r.value) + " cr "}${esc(r.client ? "from " + r.client : "")} ${esc(r.what)}</div><div class="src">${esc(r.date)} · <a href="${esc(r.link)}" target="_blank" rel="noopener">source</a></div></li>`).join("")}
        ${tk[2].map((r) => `<li><div class="t">${esc(r.broker)}: ${esc(r.rating)}${r.target ? ", target Rs " + fmt(Math.round(r.target)) : ""}${r.action ? " (" + esc(r.action) + ")" : ""}</div>${r.why ? `<div class="m">${esc(r.why)}</div>` : ""}<div class="src">${esc(r.date)} · <a href="${esc(r.link)}" target="_blank" rel="noopener">source</a></div></li>`).join("")}</ul>`;
    const body = $("#cobody");
    const callHtml = call ? await ccHtml(call) : "";
    const tlist = await getTimeline([call && call.code, ...decks.map((d) => d.code)].filter(Boolean), key);
    const tlCard = tlist.length ? `<div class="card"><h2>Timeline <span class="m">everything on record for ${esc(key)} - kept for good · ${plural(tlist.length, "entry")}</span></h2><div id="tlb" class="tl">${timelineHtml(tlist)}</div></div>` : "";
    const bsCode = call ? call.code : decks[0] ? decks[0].code : dirE ? dirE[0] : null;
    await getBsIdx();
    let story = null;
    if (bsCode && window.DESK_BSIDX.have[bsCode]) {
      window.DESK_BS = window.DESK_BS || {};
      if (!window.DESK_BS[bsCode]) { try { await loadScript("data/bs/" + bsCode + ".js" + CCV); } catch (e) { /* none */ } }
      story = window.DESK_BS[bsCode] || null;
    }
    const perDay = briefs.map((b) => { const xs = items.filter((x) => x.date === b.date); return { label: b.date.slice(5), pos: xs.filter((x) => x.s.sent === "+").length, neg: xs.filter((x) => x.s.sent === "-").length, neu: xs.filter((x) => x.s.sent !== "+" && x.s.sent !== "-").length }; })
      .map((r) => Object.assign(r, { total: r.pos + r.neg + r.neu, tip: `<b>${r.label}</b><br>${r.pos} positive · ${r.neg} negative · ${r.neu} neutral` }));
    const hasTk = tk[0].length + tk[1].length + tk[2].length + tk[3].length > 0;
    const askCard = !call && bsCode ? `<div class="card"><h2>Concall</h2><div class="m">No concall summary for this company yet - it may file its transcript later, or under a heading we only started reading today.</div>
        ${isOwner() ? `<p><a class="btn" href="${concallRequestLink(bsCode, key)}" target="_blank" rel="noopener">Summarise its latest concall</a></p>` : ""}
        ${isOwner() ? `<div class="m">Opens a one-line request on GitHub - press "Submit"; the transcript is found on BSE and summarised here in about 10 minutes.</div>` : ""}</div>` : "";
    const concallCard = call ? `<div class="card md"><h2>Concall ${esc(call.quarter)} <span class="m">filed ${esc(call.date)}</span></h2>
        <div style="margin-bottom:8px">${call.tone ? `<span class="tone ${esc(call.tone)}">${esc(call.tone)}</span>` : ""} ${call.compared ? `<span class="badge">vs last quarter</span>` : ""}
        ${call.checks.length ? `<span class="badge w">⚠ ${call.checks.length} to check</span>` : ""}
        ${call.draft ? `<span class="badge" title="Written by a lighter AI model; a full-quality version replaces it as the free allowance allows">Quick draft · full version coming</span>` : ""}</div>
        ${call.checks.length ? `<div class="warn">Highlighted figures weren't found word-for-word in the transcript - check them in the PDF.</div>` : ""}
        ${bseWarn(call)}
        <div id="ccb">${callHtml}</div><p><a href="${esc(call.pdf)}" target="_blank" rel="noopener">Original transcript (PDF)</a></p></div>` : "";
    const deckCard = decks.length ? `<div class="card md"><h2>Investor deck <span class="m">${when(decks[0].when)}</span></h2>
        ${decks[0].one ? `<p><b>${esc(decks[0].one)}</b></p>` : ""}${deckBody(decks[0])}
        <p><a href="${esc(decks[0].pdf)}" target="_blank" rel="noopener">Open the deck (PDF)</a></p>
        ${decks.length > 1 ? `<div class="m">Earlier decks: ${decks.slice(1).map((d) => `<a href="${esc(d.pdf)}" target="_blank" rel="noopener">${esc(d.when.slice(0, 10))}</a>${d.one ? ` - ${esc(d.one.slice(0, 120))}` : ""}`).join(" · ")}</div>` : ""}</div>` : "";
    const shiftLine = await (async () => {
      if (!call) return "";
      const cc2 = await getConcalls();
      const ovs = (cc2.overviews || []).filter((o) => o.sector === call.sector && (o.ind || "") === (call.ind || "") && (o.shifts || []).length);
      const ov = ovs.sort((a, b) => (a.quarter < b.quarter ? 1 : -1))[0] || (cc2.overviews || []).filter((o) => o.sector === call.sector && !o.ind && (o.shifts || []).length)[0];
      if (!ov) return "";
      const mine = new Set(call.sh || []);
      return `<div class="card shiftc"><b>Where ${esc(ov.ind || ov.sector)} is heading:</b> ${ov.shifts.map((x) => `<span class="chip${mine.has(x.name) ? " on" : ""}" title="${mine.has(x.name) ? "Its latest concall talks about this" : "Not mentioned on its latest concall"}">${mine.has(x.name) ? "✓ " : ""}${esc(x.name)}${x.stage ? ` <span class="m">${esc(x.stage)}</span>` : ""}</span>`).join(" ")}
        <a href="#concalls/${encodeURIComponent(call.sector)}">the industry's direction →</a>
        <div class="m">✓ = its own latest concall talks about it</div></div>`;
    })();
    const bizHtml = story && story.biz ? story.biz.replace(/<(p|h\d)>\s*(<strong>)?\s*PART\s*2\b[\s\S]*$/i, "").replace(/<(p|h\d)>\s*(<strong>)?\s*PART\s*1\b[^<]*(<\/strong>)?\s*<\/\1>/i, "") : "";
    // (the revenue split is in the peer comparison further down the page - not repeated here)
    const bizCard = story && story.biz ? `<div class="card md bizc"><h2>The business <span class="m">what it does, where it stands, its edge · ${esc(story.at)}</span></h2><div id="bizb">${bizHtml}</div></div>`
      : story && bsCode ? `<div class="card"><h2>The business</h2><div class="m">The business profile comes with the next refresh of "the story so far" for this company${isOwner() ? ` - <a href="${requestLink(bsCode, story.company)}" target="_blank" rel="noopener">write it now</a>` : ""}.</div></div>` : "";
    const storyCard = story ? `<div class="card md"><h2>The story so far <span class="m">last 2 years · what changed in the business, and how the stock was re-valued</span></h2>
        ${story.one ? `<p><b>${esc(story.one)}</b></p>` : ""}<div id="bspx"></div>
        ${story.moves && story.moves.length ? `<div class="m" style="margin:2px 0 8px">Shaded: biggest 4-week moves - ${story.moves.map((m) => `<span class="${m.pct >= 0 ? "up" : "dn"}">${esc(m.from.slice(2, 7))} ${m.pct > 0 ? "+" : ""}${Math.round(m.pct)}%</span>`).join(" · ")}</div>` : ""}
        <div id="storyb">${story.html}</div>
        ${(story.check || []).length ? `<div class="warn">A second model couldn't find these in the research it was written from - treat them with care:<ul>${story.check.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        <div class="m">${story.v >= 6 ? `Facts researched on the web, written by ${esc(/nemotron/i.test(story.model || "") ? "Nemotron 3 Ultra" : /gemini/i.test((story.model || "").split("+").pop()) ? "Gemini" : "AI")}${story.check && !story.check.length ? " · every claim matched to its research" : ""} · ` : ""}Researched on the web ${esc(story.at)}${story.sources ? " · sources: " + esc(story.sources) : ""} · price moves from real share-price data. Check before acting ·
        ${isOwner() ? `<a href="${requestLink(bsCode, story.company)}" target="_blank" rel="noopener">refresh it</a>` : ""}</div></div>`
      : bsCode ? `<div class="card"><h2>The story so far</h2><div class="m">Not written yet for this company${(() => { const M = window.DESK_BSIDX.meta || {}; const i = (M.next || []).findIndex((n) => sameCo(n, key)); return i >= 0 ? ` - it's number ${i + 1} in the queue` : ""; })()}.</div>
        ${isOwner() ? `<p><a class="btn" href="${requestLink(bsCode, call ? call.company : key)}" target="_blank" rel="noopener">Write it now</a></p>` : ""}
        <div class="m">Opens a one-line request on GitHub - press "Submit" and the story appears here in about 10 minutes.</div></div>` : "";
    const myNotes = getNotes().filter((n2) => n2.company && sameCo(n2.company, key));
    const notesCard = `<div class="card"><h2>My notes <span class="m">${myNotes.length ? plural(myNotes.length, "note") : "only you see these"}</span></h2>
        ${myNotes.map((n2) => noteHtml(n2, false)).join("")}<button id="conote">✎ Add a note on ${esc(key)}</button></div>`;
    const ics = ((window.DESK_TRACK || {}).ic || []).filter((r) => r.company && sameCo(r.company, key));
    const raIn = RA().filter((r) => r.matches.some((m) => sameCo(m.company, key)));
    const raOut = RA().filter((r) => sameCo(r.src, key));
    const raCard = raIn.length || raOut.length ? `<div class="card"><h2>Read-across <span class="m">${raIn.length ? "signals from bigger companies' calls that touch this one" : "what this company's call signals for smaller players"}</span></h2>
      ${raIn.slice(0, 4).map((r) => { const m = r.matches.find((x) => sameCo(x.company, key));
        return `<div class="icn"><div class="t">${raDir(r)} <a href="#companies/${encodeURIComponent(r.src)}">${esc(r.src)}</a> <span class="m">(${esc(r.quarter)})</span>: ${esc(r.trend)}</div>
          <div class="m">This company's own ${esc(m.q)} call: "${esc(m.why)}"${raRet(m, r) ? " · since the signal:" + raRet(m, r) : ""}</div></div>`; }).join("")}
      ${raOut.slice(0, 3).map(raNote).join("")}</div>` : "";
    const icCard = ics.length ? `<div class="card"><h2>Broker research <span class="m">what their reports argue · read from the news articles</span></h2>${ics.slice(0, 4).map((r) => icNote(r, false)).join("")}</div>` : "";
    const exCard = call && call.ex && call.ex.v ? `<div class="card"><h2>Management vs market <span class="m">${esc(call.quarter)} call · from the analyst Q&A${call.dl && call.dl.v ? " and last quarter's guidance" : ""}</span></h2>
      <div style="margin:4px 0">${exChip(call)} <span class="m">Market wanted:</span> <b>${esc(call.ex.focus || "")}</b></div><div>${esc(call.ex.line || "")}</div>
      ${call.dl && call.dl.v ? `<div style="margin-top:8px">${dlChip(call)} <span class="m">Said vs did:</span> ${esc(call.dl.line || "")}</div>` : ""}</div>` : "";
    const rdAll = await readsData();
    const myCode = call ? String(call.code) : "";
    const myName = (call ? call.company : decodeURIComponent(name || "")).toLowerCase();
    const myReads = rdAll.filter((v) => (myCode && (v.cc || []).map(String).includes(myCode)) || (v.c || []).some((c) => c.toLowerCase() === myName)).slice(0, 6);
    const readCard = readsCard(myReads, "Worth reading", "analysis that names this company", "");
    // reading order: what the company does | how its story has gone -> the industry's direction -> what it said on the
    // call and in the deck | what else is moving it -> how it compares with peers -> its timeline -> your notes
    const sideCards = `${exCard}${raCard}${readCard}${icCard}${hasTk ? `<div class="card"><h2>Pivots, results, orders & broker calls</h2>${trackerList()}</div>` : ""}
      <div class="card"><h2>In the news <span class="m">${plural(items.length, "story")} · ${pz}▲ ${nz}▼</span></h2>
        ${items.length >= 4 ? `<div id="cod"></div>` : ""}
        ${groups.length ? `<ul class="list" id="conl">${groups.slice(0, 10).map(newsLine).join("")}</ul>${groups.length > 10 ? `<button id="conm">Show ${groups.length - 10} more</button>` : ""}` : `<div class="m">No news in recent briefs.</div>`}</div>`;
    const topRow = bizCard || storyCard ? `<div class="cogrid co-top"><div>${bizCard || `<div class="card"><h2>The business</h2><div class="m">The business profile comes with "the story so far".</div></div>`}</div><div>${storyCard}</div></div>` : "";
    body.innerHTML = call || decks.length
      ? `${topRow}${shiftLine}<div class="cogrid"><div>${concallCard}${deckCard}</div><div>${sideCards}</div></div>${await riseCard(call)}${await peerCard(call)}${await companyMix(call)}${tlCard}${notesCard}`
      : `${topRow}<div class="grid g2" style="align-items:start"><div>${askCard}${tlCard}</div><div>${sideCards}</div></div>${notesCard}`;
    const all_ = body.querySelector(".bmix-all");
    if (all_) all_.onclick = (e) => { e.preventDefault(); const m = body.querySelector(".card.mx"); if (m) m.scrollIntoView({ behavior: "smooth", block: "start" }); };
    // side by side, columns end level: the longer one folds at the other's height, with "Show all"
    const level = () => {
      if (innerWidth <= 900) { clampBlock($("#bizb"), 700, "bizb"); clampBlock($("#storyb"), 600, "storyb"); clampBlock($("#ccb"), 900, "ccb"); return; }
      const top = body.querySelector(".co-top");
      if (top && $("#bizb") && $("#storyb")) {
        const [L, R] = top.children, bz = $("#bizb"), sb = $("#storyb");
        top.style.alignItems = "start"; L.style.display = R.style.display = "block";  // natural heights
        const lh = L.firstElementChild.offsetHeight, rh = R.firstElementChild.offsetHeight;
        if (lh > rh + 60) clampBlock(bz, Math.max(380, bz.offsetHeight - (lh - rh) - 40), "bizb");
        else if (rh > lh + 60) clampBlock(sb, Math.max(380, sb.offsetHeight - (rh - lh) - 40), "storyb");
        top.style.alignItems = ""; L.style.display = R.style.display = "";
      }
      const grid = body.querySelector(".co-top ~ .cogrid, .shiftc ~ .cogrid");
      if (grid && $("#ccb")) {
        const [L, R] = grid.children, cb = $("#ccb");
        const over = L.offsetHeight - R.offsetHeight;
        if (over > 200) clampBlock(cb, Math.max(700, cb.offsetHeight - over - 40), "ccb");
      }
    };
    setTimeout(level, 60);
    clampBlock($("#tlb"), 520, "timeline");
    if ($("#conote")) $("#conote").onclick = () => openNote({ company: key });
    bindNoteActions(body);
    if (items.length >= 4) divergingChart($("#cod"), perDay.filter((r) => r.total));
    if (story && story.pts) {
      const xs = story.pts.map((p) => p[0]), idxOf = (d) => Math.max(0, xs.findIndex((x) => x >= d));
      indexChart($("#bspx"), xs, [{ name: "Share price (Rs)", color: cssv("--s1"), values: story.pts.map((p) => p[1]) }], "Rs",
        (story.moves || []).map((m) => ({ i0: idxOf(m.from), i1: idxOf(m.to), color: cssv(m.pct >= 0 ? "--pos" : "--neg"), label: (m.pct > 0 ? "+" : "") + Math.round(m.pct) + "%" })), 200);
    }
    const more = $("#conm");
    if (more) more.onclick = () => { $("#conl").innerHTML = groups.map(newsLine).join(""); more.remove(); bindNews(); };
    const bindNews = () => body.querySelectorAll("[data-sid]").forEach((d) => { if (d.dataset.b) return; d.dataset.b = 1; d.addEventListener("click", async () => {
      currentBrief = await getBrief(d.dataset.storyDate); current = currentBrief.date; openStory(d.dataset.sid);
    }); });
    bindNews();
  }

  // figures far from the company's own quarterly results on BSE (concall = usually consolidated, BSE table may be standalone)
  function bseWarn(c) {
    const f = c.bse || [];
    if (!f.length) return "";
    const nm = { revenue_cr: "Revenue", pat_cr: "Net profit", ebitda_margin_pct: "EBITDA margin", revenue_growth_yoy_pct: "Revenue growth (YoY)" };
    const u = (k, v) => (k.endsWith("_pct") ? fmtM(v) + "%" : "Rs " + fmtM(v) + " cr");
    return `<div class="warn">Check against its BSE filing: ${f.map((x) => `${nm[x.k] || x.k} here ${u(x.k, x.say)} vs ${u(x.k, x.bse)} in its ${esc(c.quarter)} results on BSE${x.slip ? " (looks like a unit slip)" : ""}`).join("; ")}. BSE's table is standalone while concalls quote consolidated numbers, so check this one in the PDF.</div>`;
  }
  function keyFigures(c) {
    const m = c.metrics || {};
    const ks = colsFor(c.sector).filter((k) => typeof m[k] === "number");
    if (!ks.length) return "";
    return `<div class="tiles" style="margin:6px 0 4px">${ks.map((k) => `<div class="tile"><div class="v" style="font-size:19px">${fmtM(m[k])}${
      (c.bse || []).some((x) => x.k === k) ? ' <span title="Far from its BSE-filed results - see the note in the concall card" style="font-size:13px;color:#c0392b">⚠</span>' :
      c.unchecked.includes(k) ? ' <span title="Not stated word-for-word in the transcript - likely calculated" style="font-size:13px">⚠</span>' : ""}</div>
      <div class="k">${esc(MET[k][0])} · ${esc(MET[k][1])}</div></div>`).join("")}</div>
      <div class="m" style="margin-bottom:6px"><a href="#peers/${encodeURIComponent(c.sector)}">Compare with ${esc(c.sector)} peers →</a></div>`;
  }

  async function pageConcalls(sector) {
    const cc = await getConcalls();
    await loadCtx();
    if (!cc.calls.length) { view.innerHTML = empty("No concall summaries yet."); return; }
    const quarters = [...new Set(cc.calls.map((c) => c.quarter))].sort((a, b) => (a.slice(-2) + a[1] < b.slice(-2) + b[1] ? 1 : -1));
    const TONES = ["Positive", "Mixed", "Cautious", "Negative"], TC = { Positive: "--pos", Mixed: "--neu", Cautious: "--caution", Negative: "--neg" };
    const nDeck = (window.DESK_PRES || []).length;
    const st = { s: sector || "", i: "", q: "", f: "", t: "" };
    // tiles count companies, with each company's LATEST call (two quarters of one company shouldn't count twice)
    const latestPer = (arr) => { const m = new Map(); arr.forEach((c) => { const o = m.get(c.code); if (!o || o.date < c.date) m.set(c.code, c); }); return [...m.values()]; };
    const bySec = {};
    latestPer(cc.calls).forEach((c) => { const o = bySec[c.sector] = bySec[c.sector] || { n: 0 }; o.n++; const k = TONES.includes(c.tone) ? c.tone : "Mixed"; o[k] = (o[k] || 0) + 1; });
    const secs = Object.keys(bySec).sort((a, b) => a.localeCompare(b));
    const score = (o) => ((o.Positive || 0) * 3 + (o.Mixed || 0) * 2 + (o.Cautious || 0)) / o.n;
    if (!window.DESK_SEASON) { try { await loadScript("data/season.js" + CCV, 6000); } catch (e) { window.DESK_SEASON = {}; } }
    const SE = window.DESK_SEASON || {};
    const seasonCard = (SE.prog || []).length ? `<div class="card prog"><b>${SE.mode === "build" ? "Build season" : "Results season"}:</b>
      <span class="m">${SE.mode === "build" ? `since ${esc(SE.since || "")} - few calls are being filed, so the free AI allowance is completing the site before the next results season`
        : `${SE.n7 || 0} concalls filed this week - the allowance keeps up with new calls; completing the rest resumes when filings slow`}</span>
      <div class="seasonp">${SE.prog.map(([k, d, t]) => `<div><span>${esc(k)}</span><span class="progbar"><i style="width:${t ? Math.round((100 * d) / t) : 0}%"></i></span><span class="m">${fmt(d)} / ${fmt(t)}</span></div>`).join("")}</div></div>` : "";
    view.innerHTML = `${seasonCard}<h1>Concalls</h1><div class="sub">${plural(cc.calls.length, "summary")} · ${plural(cc.overviews.length, "sector overview")}${nDeck ? ` · <a href="#presentations">${plural(nDeck, "investor deck")} filed recently →</a>` : ""}</div>
      <div class="card"><h2>Management tone by sector <span class="m">tap a sector · number = companies · bar = tone of each one's latest call</span></h2>
        <div id="ktl" class="ktl"></div>
        ${legend(TONES.map((k) => [k, cssv(TC[k])]))}
        <div class="sgrid">${secs.map((k) => { const o = bySec[k]; return `<button class="stile" data-s="${esc(k)}"><span class="sn">${esc(k)}</span><span class="m">${o.n}</span>
          <span class="mb wide">${TONES.map((t) => o[t] ? `<i style="width:${(100 * o[t]) / o.n}%;background:var(${TC[t]})" title="${o[t]} ${t}"></i>` : "").join("")}</span></button>`; }).join("")}</div></div>
      <div id="kind"></div>
      <div class="filters"><select id="ks"><option value="">All sectors</option>${secs.slice().sort().map((x) => `<option>${esc(x)}</option>`).join("")}</select>
        <select id="ki" hidden><option value="">All industries</option></select>
        <select id="kq"><option value="">All quarters</option>${quarters.map((q) => `<option>${esc(q)}</option>`).join("")}</select>
        <select id="kt"><option value="">Any tone</option>${TONES.map((t) => `<option>${t}</option>`).join("")}</select>
        <select id="kso"><option value="">Newest first</option><option value="hi">Best management rating</option><option value="lo">Weakest management rating</option></select>
        <select id="ke"><option value="">vs market: any</option><option value="addressed">✔ Addressed what the market wanted</option><option value="partly">~ Partly addressed</option><option value="gap">✖ Gap - didn't address it</option></select>
        <input type="search" id="kf" placeholder="Search company or any word (cotton, capex, tariff…)"><button id="cclr" class="clr" hidden>✕ Clear filters</button></div>
      <div id="kov"></div><div class="card" style="padding:4px 8px"><div id="kl"></div></div>`;
    let shown = 40, seq = 0;
    const draw = async () => {
      const my = ++seq;
      if ($("#ks").value !== st.s) st.i = "";
      Object.assign(st, { s: $("#ks").value, q: $("#kq").value, t: $("#kt").value, f: $("#kf").value.toLowerCase() });
      $("#cclr").hidden = !(st.s || st.i || st.q || st.t || st.f);
      // industries inside the chosen sector: tone per industry, tap to narrow down
      const inSec = st.s ? latestPer(cc.calls.filter((c) => c.sector === st.s && (!st.q || c.quarter === st.q))) : [];
      const byInd = {};
      inSec.forEach((c) => { const k = c.ind || "Other"; const o = byInd[k] = byInd[k] || { n: 0 }; o.n++; const t = TONES.includes(c.tone) ? c.tone : "Mixed"; o[t] = (o[t] || 0) + 1; });
      const indKeys = Object.keys(byInd).sort((a, b) => (a === "Other") - (b === "Other") || a.localeCompare(b));
      $("#ki").hidden = indKeys.length < 2;
      $("#ki").innerHTML = `<option value="">All industries</option>` + indKeys.map((k) => `<option ${k === st.i ? "selected" : ""}>${esc(k)}</option>`).join("");
      $("#kind").innerHTML = indKeys.length > 1 ? `<div class="card"><h2>${esc(st.s)} by industry <span class="m">tap one - its companies are compared only with each other</span></h2>
        <div class="sgrid">${indKeys.map((k) => { const o = byInd[k]; return `<button class="stile itile ${k === st.i ? "on" : ""}" data-i="${esc(k)}"><span class="sn">${esc(k)}</span><span class="m">${o.n}</span>
          <span class="mb wide">${TONES.map((t) => o[t] ? `<i style="width:${(100 * o[t]) / o.n}%;background:var(${TC[t]})"></i>` : "").join("")}</span></button>`; }).join("")}</div></div>` : "";
      $("#kind").querySelectorAll(".itile").forEach((b) => b.onclick = () => { st.i = st.i === b.dataset.i ? "" : b.dataset.i; shown = 40; draw(); });
      const TX = st.f ? await ccText() : {};
      if (my !== seq) return;
      view.querySelectorAll(".stile:not(.itile)").forEach((b) => b.classList.toggle("on", b.dataset.s === st.s));
      const ov = st.s ? cc.overviews.filter((o) => o.sector === st.s && (o.ind || "") === (st.i || "") && (!st.q || o.quarter === st.q)).sort((a, b) => (a.quarter < b.quarter ? 1 : -1))[0] : null;
      const qk = (q) => { const m = /Q(\d) FY(\d+)/.exec(q || ""); return m ? Number(m[2]) * 10 + Number(m[1]) : 0; };
      const pool = cc.calls.filter((c) => (!st.s || c.sector === st.s) && c.tone);
      const qs = [...new Set(pool.map((c) => c.quarter))].filter((q) => pool.filter((c) => c.quarter === q).length >= 3).sort((a, b) => qk(a) - qk(b));
      $("#kov").innerHTML = (ov ? `<div class="card md"><h2>${esc(st.i || st.s)} - what managements are saying <span class="m">${esc(ov.quarter)} · ${ov.companies.length} companies${ov.draft ? ' · quick draft, full version coming' : ''}</span></h2>${marketLine(st.s)}<div id="kovb">${await ovHtml(ov)}</div></div>` : "");
      // tone over time, in one line: each quarter's mix, share positive and the change
      const share = (q, f) => { const xs = pool.filter((c) => c.quarter === q); return (100 * xs.filter(f).length) / xs.length; };
      const qs4 = qs.slice(-4);
      $("#ktl").innerHTML = qs4.length >= 2 ? `<span class="m">Tone over time · ${esc(st.s || "all sectors")}:</span> ${qs4.map((q, i) => {
        const p = share(q, (c) => c.tone === "Positive"), n = share(q, (c) => c.tone === "Cautious" || c.tone === "Negative");
        const d = i ? p - share(qs4[i - 1], (c) => c.tone === "Positive") : null;
        return `<span class="tq" title="${Math.round(p)}% positive, ${Math.round(n)}% cautious or negative"><b>${esc(q)}</b> <span class="mb mini"><i style="width:${p}%;background:var(--pos)"></i><i style="width:${100 - p - n}%;background:var(--neu)"></i><i style="width:${n}%;background:var(--neg)"></i></span> ${Math.round(p)}% positive${d != null && Math.abs(d) >= 1 ? ` <span class="${d > 0 ? "up" : "dn"}">${d > 0 ? "▲" : "▼"}${Math.round(Math.abs(d))}</span>` : ""}</span>`;
      }).join(" → ")}` : "";
      if (my !== seq) return;
      const calls = cc.calls.filter((c) => (!st.s || c.sector === st.s) && (!st.i || (c.ind || "Other") === st.i) && (!st.q || c.quarter === st.q) && (!st.t || c.tone === st.t) && (!$("#ke").value || (c.ex || {}).v === $("#ke").value) &&
        (!st.f || c.company.toLowerCase().includes(st.f) || (TX[c.k] || "").toLowerCase().includes(st.f))).sort((a, b) => (a.date < b.date ? 1 : -1));
      const so = $("#kso").value;
      if (so) calls.sort((a, b) => ((b.ex || {}).v ? 1 : 0) - ((a.ex || {}).v ? 1 : 0) || (so === "hi" ? mgmtScore(b) - mgmtScore(a) : mgmtScore(a) - mgmtScore(b)));
      $("#kl").innerHTML = calls.slice(0, shown).map((c) => `<div class="crow">
          <div class="ch"><a class="n" href="#companies/${encodeURIComponent(c.company)}">${esc(c.company)}</a><span class="m">${esc(c.quarter)}${st.s ? "" : " · " + esc(c.sector)}${c.ind && !st.i ? " · " + esc(c.ind) : ""} · ${esc(c.date.slice(5))}</span>
          <span class="r2">${deckFor(c) ? `<a class="badge" href="${esc(deckFor(c).pdf)}" target="_blank" rel="noopener" title="Investor deck filed with this call">deck</a>` : ""}${c.compared ? `<span class="badge" title="Includes what changed vs last quarter">vs last qtr</span>` : ""}
          ${c.checks.length ? `<span class="badge w" title="Figures not found word-for-word in the transcript">⚠ ${c.checks.length}</span>` : ""}
          ${c.tone ? `<span class="tone ${esc(c.tone)}">${esc(c.tone)}</span>` : ""}${scoreBadge(c)}${c.draft ? ` <span class="m" title="Quick draft by a lighter model - full version coming">· draft</span>` : ""}</span></div>
          <div class="cp">${esc(c.one || "")} <a href="#companies/${encodeURIComponent(c.company)}">full summary →</a></div>
          ${scoreWhy(c)}${RA().filter((r) => r.src_code === c.code && r.date === c.date).map((r) => `<div class="cx2">${raDir(r)} <span class="m">Read-across:</span> ${esc(r.trend)} <span class="m">→</span> ${r.matches.slice(0, 5).map((m) => `<a href="#companies/${encodeURIComponent(m.company)}">${esc(m.company)}</a>`).join(", ")}</div>`).join("")}</div>`).join("")
        + (calls.length > shown ? `<button id="kmore" style="margin:8px">Show ${Math.min(80, calls.length - shown)} more${calls.length - shown > 80 ? ` (${calls.length - shown} left)` : ""}</button>` : "")
        || empty("Nothing matches.");
      const mb = $("#kmore"); if (mb) mb.onclick = () => { shown += 80; draw(); };
    };
    $("#ks").value = st.s;
    view.querySelectorAll(".stile:not(.itile)").forEach((b) => b.addEventListener("click", () => { $("#ks").value = $("#ks").value === b.dataset.s ? "" : b.dataset.s; shown = 40; draw(); }));
    ["ks", "kq", "kt", "ke", "kso"].forEach((id) => { $("#" + id).onchange = () => { shown = 40; draw(); }; });
    $("#ki").onchange = () => { st.i = $("#ki").value; shown = 40; draw(); };
    $("#kf").oninput = () => { shown = 40; draw(); };
    $("#cclr").onclick = () => { ["ks", "kq", "kt", "kf", "ke", "kso"].forEach((id) => { $("#" + id).value = ""; }); st.i = ""; shown = 40; draw(); };
    draw();
  }

  const FIN = ["Banks", "NBFC & Financial Services", "Capital Markets & Wealth", "Insurance"];
  const MET = {
    revenue_cr: ["Revenue", "Rs cr"], revenue_growth_yoy_pct: ["Revenue growth", "% YoY"],
    ebitda_margin_pct: ["EBITDA margin", "%"], ebitda_margin_change_bps_yoy: ["Margin change", "bps YoY"],
    pat_cr: ["PAT", "Rs cr"], pat_growth_yoy_pct: ["PAT growth", "% YoY"], capacity_utilisation_pct: ["Utilisation", "%"],
    net_debt_cr: ["Net debt", "Rs cr (−=cash)"], capex_guidance_cr: ["Capex guidance", "Rs cr"],
    loan_book_or_aum_growth_yoy_pct: ["Loan/AUM growth", "% YoY"], nim_pct: ["NIM", "%"],
    gross_npa_pct: ["Gross NPA", "%"], credit_cost_pct: ["Credit cost", "%"],
  };
  const colsFor = (sector) => FIN.includes(sector)
    ? ["loan_book_or_aum_growth_yoy_pct", "nim_pct", "gross_npa_pct", "credit_cost_pct", "pat_cr", "pat_growth_yoy_pct"]
    : ["revenue_cr", "revenue_growth_yoy_pct", "ebitda_margin_pct", "ebitda_margin_change_bps_yoy", "pat_growth_yoy_pct",
       "capacity_utilisation_pct", "net_debt_cr", "capex_guidance_cr"];
  const TONE_N = { Positive: 3, Mixed: 2, Cautious: 1, Negative: 0 };
  const fmtM = (v) => (v == null ? "–" : Math.abs(v) >= 100 ? fmt(Math.round(v)) : String(Math.round(v * 10) / 10));

  /* ------------------------------------------------------------ company page: how it stands against its peers */
  async function getFund() {
    if (!window.DESK_FUND) { try { await loadScript("data/fund.js" + CCV, 8000); } catch (e) { window.DESK_FUND = {}; } }
    return window.DESK_FUND || {};
  }
  /* ------------------------------------------------------------ business mix: how peers' revenue splits */
  /* ------------------------------------------------------------ rising businesses: a newer line growing fast */
  async function getRise() {
    if (!window.DESK_RISE) { try { await loadScript("data/rising.js"); } catch (e) { window.DESK_RISE = {}; } }
    return window.DESK_RISE || {};
  }
  const RISE_TAG = { "fast growth": "Fast growth", "better margin": "Better margin", "target set": "Target set", "now sizeable": "Now sizeable" };
  function riseItem(x) {
    const f = (v) => "Rs " + Number(v).toLocaleString("en-IN") + " cr";
    const figs = [];
    if (x.rev != null) figs.push(`${x.period ? esc(x.period) + ": " : ""}<b>${f(x.rev)}</b>${x.was_rev != null ? ` vs ${f(x.was_rev)}${x.was_period ? " in " + esc(x.was_period) : ""}` : ""}`);
    if (x.g_calc != null) figs.push(`<b>${x.g_calc > 0 ? "+" : ""}${x.g_calc}%</b> <span class="m">(worked out from the two figures)</span>`);
    else if (x.growth != null) figs.push(`growth <b>${x.growth}%</b>`);
    if (x.pct != null) figs.push(`<b>${x.pct}%</b> of revenue`);
    else if (x.share_calc != null) figs.push(`about <b>${x.share_calc}%</b> of the quarter's reported revenue <span class="m">(worked out)</span>`);
    const tr = (x.trend || []).map((t) => `${esc(t.q)}: ${t.rev != null ? f(t.rev) : (t.pct ?? t.share_calc) + "%"}`).join(" → ");
    return `<div class="rb-i"><div><b>${esc(x.n)}</b> ${(x.tags || []).map((t) => `<span class="chip rb-t">${esc(RISE_TAG[t] || t)}</span>`).join(" ")}</div>
      ${x.what ? `<div>${esc(x.what)}</div>` : ""}
      ${figs.length ? `<div>${figs.join(" · ")}</div>` : ""}
      ${tr ? `<div class="m">Quarter by quarter: ${tr}</div>` : ""}
      ${x.margin ? `<div><span class="m">Margin:</span> ${esc(x.margin)}</div>` : ""}
      ${x.target ? `<div><span class="m">Management's target:</span> ${esc(x.target)}</div>` : ""}
      ${x.quote ? `<div class="m rb-q">From the call: "${esc(x.quote)}"</div>` : ""}</div>`;
  }
  async function riseCard(call) {
    if (!call) return "";
    const R = await getRise();
    const v = R[call.code];
    if (!v || !(v.items || []).length) return "";
    return `<div class="card rb"><h2>Rising business <span class="m">a newer line growing fast that could lift growth and returns · from the ${esc(v.q)} call and deck · figures as stated</span></h2>${v.items.map(riseItem).join("")}</div>`;
  }
  function lessonsHtml(L) {
    const rows = Object.entries(L || {}).filter(([, v]) => (v.seen || []).length);
    if (!rows.length) return "";
    const what = { "no bullets": "write every item as its own bullet", fragments: "explain each bullet in full sentences", uses: "cover all the stories", "speaks to the reader": "write as neutral news" };
    return `<div class="m" style="margin-top:10px">Lessons - when a section comes out weak, its next write-up is told what went wrong; the lesson is dropped after it comes out right twice:</div><ul class="list">${rows.map(([sec, v]) =>
      `<li><b>${esc(sec)}</b>: ${v.fix.length ? `now told to ${v.fix.map((k) => what[k] || k).join(", ")}` : "came out right twice - lesson dropped"} <span class="m">· weak: ${esc(v.seen.slice(-3).join("; "))}</span></li>`).join("")}</ul>`;
  }
  async function pageRising(names) {
    const R = await getRise();
    const st = store.get("rise", { q: "", sec: "", tag: "", w: false, lim: 30 });
    const rows0 = Object.entries(R).flatMap(([code, v]) => (v.items || []).map((x) => ({ ...x, code, company: v.company, q: v.q, sector: v.sector || "Other" })));
    const secs = [...new Set(rows0.map((r) => r.sector))].sort();
    view.innerHTML = `<h1>Trackers</h1>
      <div class="sub">Newer business lines growing fast inside a company - the kind that can lift its growth and return ratios in 2-3 quarters (a defence arm in an explosives maker, a CDMO arm in an API maker). Read from each company's latest concall, deck and profile; every figure is as the company stated it, growth and share are worked out from those figures. Strongest signals first.</div>
      <div class="cotabs">${Object.keys(names).map((k) => `<button data-go="#trackers/${k}" class="${k === "rising" ? "on" : ""}">${names[k]}</button>`).join("")}</div>
      <div class="filters"><input type="search" id="rq" placeholder="Search company or business" value="${esc(st.q)}">
        <select id="rs"><option value="">All sectors</option>${secs.map((x) => `<option ${x === st.sec ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
        <select id="rt"><option value="">Any signal</option>${Object.entries(RISE_TAG).map(([k, l]) => `<option value="${k}" ${k === st.tag ? "selected" : ""}>${l}</option>`).join("")}</select>
        <label class="m"><input type="checkbox" id="rw" ${st.w ? "checked" : ""}> Watchlist only</label></div>
      <div id="rbody"></div>`;
    const draw = () => {
      Object.assign(st, { q: $("#rq").value, sec: $("#rs").value, tag: $("#rt").value, w: $("#rw").checked });
      store.set("rise", st);
      const q = st.q.toLowerCase();
      const rows = rows0.filter((r) => (!q || r.company.toLowerCase().includes(q) || r.n.toLowerCase().includes(q))
        && (!st.sec || r.sector === st.sec) && (!st.tag || (r.tags || []).includes(st.tag)) && (!st.w || isWatch(r.company)))
        .sort((a, b) => (b.score || 0) - (a.score || 0));
      if (!rows.length) { $("#rbody").innerHTML = empty(rows0.length ? "Nothing for these filters." : "Being read from the latest concalls - the first ones appear after the next few updates."); return; }
      $("#rbody").innerHTML = `<div class="card"><h2>${rows.length} rising business${rows.length === 1 ? "" : "es"}</h2>
        ${rows.slice(0, st.lim).map((r) => `<div class="rb-row"><div class="rb-co"><a href="#companies/${encodeURIComponent(r.company)}">${esc(r.company.replace(/\s+(Ltd\.?|Limited)$/i, ""))}</a> <span class="m">${esc(r.sector)} · ${esc(r.q)}</span></div>${riseItem(r)}</div>`).join("")}
        ${rows.length > st.lim ? `<button class="kmore" id="rmore">Show all ${rows.length}</button>` : ""}</div>`;
      if ($("#rmore")) $("#rmore").onclick = () => { st.lim = 9999; draw(); };
    };
    ["#rq", "#rs", "#rt", "#rw"].forEach((sel) => $(sel).addEventListener(sel === "#rq" ? "input" : "change", draw));
    draw();
  }
  async function getSeg() {
    if (!window.DESK_SEG) { try { await loadScript("data/segments.js"); } catch (e) { window.DESK_SEG = { cos: {}, reads: {} }; } }
    return window.DESK_SEG;
  }
  const MIXPAL = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6"];
  const DIMN = { segment: "Segments", product: "Products", customer: "Customers", channel: "Channels", geography: "Geography" };
  // the company's own mix, shown inside "The business" card, with a few peers' bars right under it
  async function bizMix(call) {
    if (!call) return "";
    const [cc, F, S] = await Promise.all([getConcalls(), getFund(), getSeg()]);
    const v = S.cos[call.code];
    if (!v || !(v.dims || []).length) return "";
    const color = {}; let ci = 0;
    const col = (n) => { const k = n.toLowerCase().replace(/[^a-z]/g, "").slice(0, 12); if (!(k in color)) color[k] = MIXPAL[ci++ % MIXPAL.length]; return cssv(color[k]); };
    const sh = (d, p) => (v.shift || []).find((x) => x.dim === d.dim && x.n === p.n);
    const bar = (d, w, shOf) => `<div class="mx-bar">${d.parts.map((p) => `<span style="width:${p.pct}%;background:${col(p.n)}" title="${esc(p.n)} ${p.pct}%"></span>`).join("")}</div>
      <div class="mx-lab">${d.parts.map((p) => { const x = shOf && shOf(d, p); return `<span><i style="background:${col(p.n)}"></i>${esc(p.n)} <b>${p.pct}%</b>${x ? ` <span class="mx-sh ${x.pp > 0 ? "up" : "dn"}" title="${x.then}% → ${x.now}% since ${esc(x.since)}">${x.pp > 0 ? "▲" : "▼"}${Math.abs(x.pp)}pp</span>` : ""}${p.m != null ? ` <em>margin ${p.m}%</em>` : ""}</span>`; }).join("")}</div>`;
    const byCo = {};
    cc.calls.forEach((c) => { const k = norm(c.company); if (!byCo[k] || c.date > byCo[k].date) byCo[k] = c; });
    const all = Object.values(byCo).filter((c) => c.code !== call.code && (S.cos[c.code] || {}).dims && S.cos[c.code].dims.length);
    let peers = call.ind ? all.filter((c) => c.ind === call.ind) : [];
    if (peers.length < 2) peers = all.filter((c) => c.sector === call.sector);
    peers = peers.sort((a, b) => ((F[b.code] || {}).mcap || 0) - ((F[a.code] || {}).mcap || 0)).slice(0, 4);
    const main = (x) => x.dims.find((d) => d.dim === "segment") || x.dims.find((d) => d.dim === "product") || x.dims[0];
    const em = (c) => ((c.metrics || {}).ebitda_margin_pct != null ? `EBITDA ${Math.round(c.metrics.ebitda_margin_pct * 10) / 10}%` : "");
    return `<div class="bmix"><h3>How its revenue splits <span class="m">${esc(v.basis || "")} · from its call and deck</span></h3>
      ${v.dims.map((d) => `<div class="bmix-d"><div class="m">${esc(DIMN[d.dim] || d.dim)}${d.was_period ? " · ▲▼ vs " + esc(d.was_period) : ""}</div>${bar(d, 100, sh)}</div>`).join("")}
      ${peers.length ? `<div class="bmix-p"><div class="m">Peers' split${em(call) ? ` · this company: ${em(call)}` : ""}</div>${peers.map((c) => { const pv = S.cos[c.code], d = main(pv);
        return `<div class="bmix-pr"><a href="#companies/${encodeURIComponent(c.company)}">${esc(c.company.replace(/ (Ltd|Limited)\.?$/, ""))}</a><span class="m">${esc(DIMN[d.dim] || d.dim)}${em(c) ? " · " + em(c) : ""}</span>${bar(d, 100)}</div>`; }).join("")}
        <a href="#" class="bmix-all">Full comparison with margins and returns ↓</a></div>` : `<div class="m" style="margin-top:6px">Peers' splits appear here as their calls and decks are read.</div>`}</div>`;
  }
  // rows: latest calls (with .code, .company, .metrics); me: the company to highlight; scope: "sector|industry"
  function mixCard(rows, S, F, me, scope, title) {
    const have = rows.filter((c) => (S.cos[c.code] || {}).dims && S.cos[c.code].dims.length);
    if (have.length < 2 && !(me && have.length)) return "";
    const main = (v) => v.dims.find((d) => d.dim === "segment") || v.dims.find((d) => d.dim === "product") || v.dims[0];
    const color = {}; let ci = 0;
    const col = (n) => { const k = n.toLowerCase().replace(/[^a-z]/g, "").slice(0, 12); if (!(k in color)) color[k] = MIXPAL[ci++ % MIXPAL.length]; return cssv(color[k]); };
    const shiftOf = (v, d, p) => (v.shift || []).find((x) => x.dim === d.dim && x.n === p.n);
    const arrow = (x) => (x ? ` <span class="mx-sh ${x.pp > 0 ? "up" : "dn"}" title="${x.then}% → ${x.now}% since ${esc(x.since)}">${x.pp > 0 ? "▲" : "▼"}${Math.abs(x.pp)}pp</span>` : "");
    const bar = (d, v) => `<div class="mx-bar">${d.parts.map((p) => `<span style="width:${p.pct}%;background:${col(p.n)}" title="${esc(p.n)} ${p.pct}%${p.calc ? " (worked out)" : ""}${p.m != null ? " · margin " + p.m + "%" : ""}"></span>`).join("")}</div>
      <div class="mx-lab">${d.parts.map((p) => `<span><i style="background:${col(p.n)}"></i>${esc(p.n)} <b>${p.pct}%</b>${arrow(v && shiftOf(v, d, p))}${p.m != null ? ` <em>margin ${p.m}%</em>` : ""}</span>`).join("")}</div>`;
    const F_ = (c, k) => ((F[c.code] || {})[k] ?? null);
    const num = (v, u) => (v == null ? "–" : `${Math.round(v * 10) / 10}${u}`);
    const order = have.slice().sort((a, b) => ((F[b.code] || {}).mcap || 0) - ((F[a.code] || {}).mcap || 0)).slice(0, 12);
    if (me && !order.some((c) => c.code === me.code) && (S.cos[me.code] || {}).dims) order.push(me);
    const read = S.reads[scope];
    // where the mix is moving: the biggest shifts in this peer set (a mix shift can change how the market values a stock)
    const moves = order.flatMap((c) => (S.cos[c.code].shift || []).map((x) => ({ ...x, c })))
      .sort((a, b) => Math.abs(b.pp) - Math.abs(a.pp)).filter((x, i, arr) => arr.findIndex((y) => y.c.code === x.c.code) === i).slice(0, 6);
    return `<div class="card mx"><h2>${esc(title || "Business mix vs peers")} <span class="m">how revenue splits, from each company's own call and deck · why margins and returns differ</span></h2>
      ${read ? `<div class="mx-read">${read.html}</div>` : ""}
      ${moves.length ? `<div class="mx-moves"><b>Where the mix is moving</b> ${moves.map((x) => `<span class="mx-mv"><a href="#companies/${encodeURIComponent(x.c.company)}">${esc(x.c.company.replace(/ (Ltd|Limited)\.?$/, ""))}</a>: ${esc(x.n)} ${x.then}% → <b>${x.now}%</b> <span class="mx-sh ${x.pp > 0 ? "up" : "dn"}">${x.pp > 0 ? "▲" : "▼"}${Math.abs(x.pp)}pp</span> <span class="m">since ${esc(x.since)}</span></span>`).join("")}</div>` : ""}
      <div style="overflow-x:auto"><table class="mx-t"><tr><th>Company</th><th>Revenue mix</th><th>Also</th><th>EBITDA margin<br><span class="m">% latest qtr</span></th><th>Operating margin<br><span class="m">% last FY</span></th><th>ROE<br><span class="m">%</span></th></tr>
      ${order.map((c) => { const v = S.cos[c.code], d = main(v), others = v.dims.filter((x) => x !== d);
        return `<tr class="${me && c.code === me.code ? "me" : ""}"><td><a href="#companies/${encodeURIComponent(c.company)}">${esc(c.company)}</a>${v.model ? `<div class="m mx-mod">${esc(v.model)}</div>` : ""}</td>
          <td class="mx-c"><div class="m" style="font-size:11px">${esc(DIMN[d.dim] || d.dim)}${v.basis ? " · " + esc(v.basis) : ""}</div>${bar(d, v)}</td>
          <td class="mx-o">${others.map((o) => `<div><span class="m">${esc(DIMN[o.dim] || o.dim)}:</span> ${o.parts.map((p) => `${esc(p.n)} ${p.pct}%${arrow(shiftOf(v, o, p))}`).join(", ")}</div>`).join("") || "–"}</td>
          <td>${num((c.metrics || {}).ebitda_margin_pct, "%")}</td><td>${num(F_(c, "opm_fy"), "%")}</td><td>${num(F_(c, "roe"), "%")}</td></tr>`; }).join("")}
      </table></div>
      <div class="m" style="font-size:11.5px;margin-top:6px">Shares are what each company said on its latest call or deck (worked-out ones are marked on hover). ▲▼ = change in percentage points against an earlier share the company stated, or last quarter's call. Companies that gave no split aren't shown.</div></div>`;
  }

  async function companyMix(call) {
    if (!call) return "";
    const [cc, F, S] = await Promise.all([getConcalls(), getFund(), getSeg()]);
    if (!(S.cos[call.code] || {}).dims) return "";
    const byCo = {};
    cc.calls.forEach((c) => { const k = norm(c.company); if (!byCo[k] || c.date > byCo[k].date) byCo[k] = c; });
    const latest = Object.values(byCo);
    let set = call.ind ? latest.filter((c) => c.ind === call.ind) : [], scope = call.sector + "|" + (call.ind || "");
    if (set.filter((c) => (S.cos[c.code] || {}).dims).length < 3) { set = latest.filter((c) => c.sector === call.sector); scope = call.sector + "|" + (call.ind || ""); }
    return mixCard(set, S, F, call, scope, "Business mix vs peers" + (call.ind ? " in " + call.ind : ""));
  }
  async function peerCard(call) {
    if (!call) return "";
    const [cc, F] = await Promise.all([getConcalls(), getFund()]);
    const byCo = {};
    cc.calls.forEach((c) => { const k = norm(c.company); if (!byCo[k] || c.date > byCo[k].date) byCo[k] = c; });
    const latest = Object.values(byCo).filter((c) => F[c.code] && (F[c.code].rev != null || F[c.code].mcap != null));
    if (!F[call.code]) return "";
    let set = call.ind ? latest.filter((c) => c.ind === call.ind) : [];
    let scope = call.ind || call.sector;
    if (set.length < 3) { set = latest.filter((c) => c.sector === call.sector); scope = call.sector; }
    if (set.length < 2) return "";
    const fin = FIN.includes(call.sector);
    const me = norm(call.company);
    const size = (c) => (F[c.code] || {}).mcap ?? (F[c.code] || {}).rev ?? -1;
    // the biggest names in the peer set, plus the company itself
    let rows = set.slice().sort((a, b) => size(b) - size(a)).slice(0, 10);
    if (!rows.some((c) => norm(c.company) === me)) rows = rows.slice(0, 9).concat(set.filter((c) => norm(c.company) === me));
    // annual figures only (the quarter is what the concall section is for); lenders: no operating margin / interest cover
    const COLS = [["mcap", "Market cap", "Rs cr"], ["rev", fin ? "Total income" : "Revenue", "Rs cr, FY"], ["rev_g", "Growth", "% last FY"],
      ["rev_cagr3", "Growth", "% a yr, 3 yr"], ...(fin ? [] : [["opm_fy", "Operating margin", "%"]]), ["np", "Net profit", "Rs cr, FY"],
      ["np_cagr3", "Profit growth", "% a yr, 3 yr"], ["npm_fy", "Net margin", "%"], ["roe", "ROE", "%"], ...(fin ? [] : [["icr", "Interest cover", "x"]]),
      ["pe", "P/E", "x", 1], ["pb", "P/B", "x", 1]];
    const val = (c, k) => (F[c.code] || {})[k] ?? null;
    const cols = COLS.filter(([k]) => rows.filter((c) => val(c, k) != null).length >= 2);
    if (!cols.length) return "";
    // where it stands: rank among peers that have the figure (lower is better for NPA, credit cost, debt, P/E, P/B)
    const meRow = rows.find((c) => norm(c.company) === me);
    const median = (xs) => { const v = xs.slice().sort((a, b) => a - b); const n = v.length; return n ? (n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2) : null; };
    const stand = cols.map(([k, label, unit, low]) => {
      const ok = (v) => v != null && !(k === "pe" && v <= 0);
      const vs = set.map((c) => val(c, k)).filter(ok), mine = val(meRow, k);
      if (!ok(mine) || vs.length < 3) return null;
      const rank = 1 + vs.filter((v) => (low ? v < mine : v > mine)).length;
      return { k, label, unit, rank, n: vs.length, med: median(vs), mine, low };
    }).filter(Boolean);
    const pick = (k) => stand.find((x) => x.k === k);
    const say = (x, what) => x ? `<span class="pst ${x.rank <= Math.ceil(x.n / 3) ? "good" : x.rank > x.n - Math.ceil(x.n / 3) ? "bad" : ""}"><b>${what}</b> #${x.rank} of ${x.n}
        <span class="m">(${fmtM(x.mine)}${x.unit.startsWith("%") || x.unit === "x" ? (x.unit === "x" ? "x" : "%") : ""} vs median ${fmtM(x.med)}${x.unit === "x" ? "x" : x.unit.startsWith("%") ? "%" : ""})</span></span>` : "";
    const summary = [say(pick("mcap") || pick("rev"), "Scale"), say(pick("rev_cagr3"), "3-yr growth"), say(pick("np_cagr3"), "3-yr profit growth"),
      fin ? say(pick("npm_fy"), "Net margin") : say(pick("opm_fy"), "Margin"), say(pick("roe"), "ROE"), fin ? say(pick("pb"), "Valuation (P/B)") : say(pick("pe"), "Valuation (P/E)")];
    const mine = F[call.code] || {}, H = mine.hist;
    const trend = H && H.rev && H.rev.length > 1 ? (() => {
      const r = H.rev.slice().reverse(), n = (H.np || []).slice().reverse(), y = H.y.slice().reverse();
      const mx = Math.max(...r.filter((v) => v != null), 1);
      return `<div class="ptrend"><span class="m">${esc(call.company.replace(/\s+(Ltd|Limited)\.?(-\$)?$|-\$$/i, ""))}, FY${esc(y[0])}–FY${esc(y[y.length - 1])}:</span>
        ${r.map((v, i) => `<span class="pbar" title="FY${esc(y[i])}: revenue Rs ${fmtM(v)} cr, net profit Rs ${fmtM(n[i])} cr"><i style="height:${v == null ? 0 : Math.max(4, Math.round((34 * v) / mx))}px"></i><em>${esc(String(y[i]).slice(-2))}</em></span>`).join("")}
        <span class="m">revenue Rs ${fmtM(r[0])} → ${fmtM(r[r.length - 1])} cr · net profit Rs ${fmtM(n[0])} → ${fmtM(n[n.length - 1])} cr${mine.ttm_rev ? ` · last 4 quarters: revenue Rs ${fmtM(mine.ttm_rev)} cr, profit Rs ${fmtM(mine.ttm_np)} cr` : ""}</span></div>`;
    })() : "";
    let sortK = cols[0][0], dir = -1;
    const table = () => {
      const sorted = rows.slice().sort((a, b) => { const x = val(a, sortK), y = val(b, sortK); if (x == null) return 1; if (y == null) return -1; return (x - y) * dir; });
      return `<tr><th>Company</th>${cols.map(([k, l, u]) => `<th data-k="${k}">${esc(l)}<br><span class="m">${esc(u)}</span>${sortK === k ? (dir < 0 ? " ▼" : " ▲") : ""}</th>`).join("")}<th>Concall</th></tr>`
        + sorted.map((c) => `<tr class="${norm(c.company) === me ? "pme" : ""}"><td><a href="#companies/${encodeURIComponent(c.company)}">${esc(c.company.replace(/\s+(Ltd|Limited)\.?(-\$)?$|-\$$/i, ""))}</a><br><span class="m">${(F[c.code] || {}).fy ? "FY" + esc(F[c.code].fy) : ""}</span></td>
          ${cols.map(([k]) => `<td class="num">${k === "pe" && val(c, k) != null && val(c, k) < 0 ? '<span class="m">loss</span>' : fmtM(val(c, k))}</td>`).join("")}
          <td>${c.tone ? `<span class="tone ${esc(c.tone)}">${esc(c.tone)}</span>` : "–"}${(c.ex || {}).v ? ` ${scoreBadge(c)}` : ""}</td></tr>`).join("");
    };
    setTimeout(() => {
      const t = $("#cpt"); if (!t) return;
      const wire = () => t.querySelectorAll("th[data-k]").forEach((h) => h.onclick = () => { const k = h.dataset.k; dir = sortK === k ? -dir : -1; sortK = k; t.innerHTML = table(); wire(); });
      wire();
    }, 0);
    return `<div class="card"><h2>Against its peers <span class="m">${esc(scope)} · ${rows.length} of ${set.length} companies, largest first · annual results and ratios from BSE · tap a column to sort</span></h2>
      ${summary.filter(Boolean).length ? `<div class="pstand">${summary.filter(Boolean).join("")}</div>` : ""}${trend}
      <div class="tw"><table class="peer cpeer" id="cpt">${table()}</table></div>
      <div class="m"><a href="#peers/${encodeURIComponent(call.sector)}">Full ${esc(call.sector)} comparison →</a></div></div>`;
  }

  async function pagePeers(sector) {
    const cc = await getConcalls();
    const byCo = {};
    cc.calls.forEach((c) => { const k = norm(c.company); if (!byCo[k] || c.date > byCo[k].date) byCo[k] = c; });
    const latest = Object.values(byCo);
    const withM = latest.filter((c) => Object.values(c.metrics || {}).some((v) => typeof v === "number"));
    if (!withM.length) { view.innerHTML = empty("Peer figures appear here as concalls are summarised."); return; }
    const counts = {};
    withM.forEach((c) => { counts[c.sector] = (counts[c.sector] || 0) + 1; });
    const sectors = Object.keys(counts).sort((a, b) => counts[b] - counts[a] || a.localeCompare(b));
    sector = sectors.includes(sector) ? sector : sectors[0];
    const secRows = withM.filter((c) => c.sector === sector);
    const indList = [...new Set(secRows.map((c) => c.ind).filter(Boolean))].sort();
    let pind = store.get("peerind:" + sector, ""); if (!indList.includes(pind)) pind = "";
    const rows = secRows.filter((c) => !pind || c.ind === pind);
    // only columns that at least one company in this sector actually reported
    const cols = colsFor(sector).filter((k) => rows.some((c) => typeof c.metrics[k] === "number"));
    const fin = FIN.includes(sector);
    const xKey = fin ? "loan_book_or_aum_growth_yoy_pct" : "revenue_growth_yoy_pct";
    const yKey = fin ? "nim_pct" : "ebitda_margin_pct";

    // market-wide: guidance and tone shift by sector
    const guid = {}, shift = {};
    latest.forEach((c) => {
      const gd = (c.metrics || {}).guidance;
      if (gd && gd !== "none") { const g = guid[c.sector] = guid[c.sector] || {}; const k = gd === "initiated" ? "raised" : gd; g[k] = (g[k] || 0) + 1; }
      if (c.prev_tone && c.tone && c.prev_tone in TONE_N && c.tone in TONE_N) {
        const t = shift[c.sector] = shift[c.sector] || { pos: 0, neg: 0, neu: 0 };
        const d = TONE_N[c.tone] - TONE_N[c.prev_tone];
        if (d > 0) t.pos++; else if (d < 0) t.neg++; else t.neu++;
      }
    });

    view.innerHTML = `<h1>Peer comparison</h1>
      <div class="sub">Key figures from each company's latest concall · ⚠ = not stated word-for-word in the transcript (usually calculated) · tap a company for its summary</div>
      <div class="filters"><select id="ps">${sectors.map((s) => `<option ${s === sector ? "selected" : ""}>${esc(s)} (${counts[s]})</option>`).join("")}</select>
        ${indList.length > 1 ? `<select id="pi"><option value="">All industries in ${esc(sector)}</option>${indList.map((i) => `<option ${i === pind ? "selected" : ""}>${esc(i)}</option>`).join("")}</select>` : ""}</div>
      <div class="card"><h2>${esc(pind || sector)} <span class="m">${plural(rows.length, "company")}${pind ? " · like-for-like within " + esc(sector) : indList.length > 1 ? " · pick an industry to compare like with like" : ""}</span></h2>
        <div style="overflow-x:auto"><table class="peer" id="pt"></table></div></div>
      <div id="mixslot"></div>
      <div class="grid g2">
        <div class="card"><h2>${esc(MET[xKey][0])} vs ${esc(MET[yKey][0])} <span class="m">dashed lines = sector median</span></h2><div id="c-sc"></div></div>
        <div class="card"><h2>Rank by <select id="rk">${cols.map((k) => `<option value="${k}" ${k === yKey ? "selected" : ""}>${esc(MET[k][0])}</option>`).join("")}</select></h2><div id="c-rk"></div><div id="t-rk"></div></div>
      </div>
      <div class="grid g2">
        <div class="card"><h2>Guidance this quarter <span class="m">all sectors</span></h2>
          ${legend([["Raised", cssv("--pos")], ["Maintained", cssv("--neu")], ["Cut", cssv("--neg")]])}<div id="c-gd"></div><div id="t-gd"></div></div>
        <div class="card"><h2>Tone vs last quarter <span class="m">companies whose management sounded better / worse</span></h2>
          ${legend([["Worse", cssv("--neg")], ["Better", cssv("--pos")]])}<div id="c-sh"></div><div id="t-sh"></div></div>
      </div>`;
    $("#ps").onchange = (e) => go("#peers/" + encodeURIComponent(e.target.value.replace(/ \(\d+\)$/, "")));
    if ($("#pi")) $("#pi").onchange = (e) => { store.set("peerind:" + sector, e.target.value); route(); };

    let sortKey = yKey, dir = -1;
    const drawTable = () => {
      const val = (c, k) => (k === "company" ? c.company : k === "mg" ? ((c.ex || {}).v ? mgmtScore(c) : null) : k === "tone" ? (TONE_N[c.tone] ?? -1) : k === "guidance" ? (c.metrics.guidance || "") : c.metrics[k]);
      const sorted = rows.slice().sort((a, b) => {
        const x = val(a, sortKey), y = val(b, sortKey);
        if (x == null) return 1; if (y == null) return -1;
        return (x > y ? 1 : x < y ? -1 : 0) * dir;
      });
      const th = (k, label, unit) => `<th data-k="${k}" title="Sort">${esc(label)}${unit ? `<br><span class="m">${esc(unit)}</span>` : ""}${sortKey === k ? (dir < 0 ? " ▼" : " ▲") : ""}</th>`;
      $("#pt").innerHTML = `<tr>${th("company", "Company")}${th("mg", "Tone & rating", "/8 · tap")}${cols.map((k) => th(k, MET[k][0], MET[k][1])).join("")}${th("guidance", "Guidance")}</tr>` +
        sorted.map((c) => `<tr><td><a href="#companies/${encodeURIComponent(c.company)}">${esc(c.company.replace(/\s+(Ltd|Limited)\.?(-\$)?$|-\$$/i, ""))}</a><br><span class="m">${esc(c.quarter)}</span></td>
          <td>${c.tone ? `<span class="tone ${esc(c.tone)}">${esc(c.tone)}</span>` : "–"}${c.prev_tone && c.prev_tone !== c.tone ? `<br><span class="m">was ${esc(c.prev_tone)}</span>` : ""}
            ${(c.ex || {}).v ? `<details class="why"><summary>${scoreBadge(c)}</summary><div class="whypop">${scoreWhy(c)}</div></details>` : ""}</td>
          ${cols.map((k) => `<td class="num">${fmtM(c.metrics[k])}${(c.bse || []).some((x) => x.k === k) ? ' <span title="Far from its BSE-filed results - check" style="color:#c0392b">⚠</span>' : c.unchecked.includes(k) && c.metrics[k] != null ? ' <span title="Not stated word-for-word in the transcript - likely calculated">⚠</span>' : ""}</td>`).join("")}
          <td>${esc(c.metrics.guidance && c.metrics.guidance !== "none" ? c.metrics.guidance : "–")}</td></tr>`).join("");
      $("#pt").querySelectorAll("th").forEach((t) => t.onclick = () => { const k = t.dataset.k; dir = sortKey === k ? -dir : -1; sortKey = k; drawTable(); });
    };
    drawTable();
    Promise.all([getSeg(), getFund()]).then(([S, F]) => {
      const el = $("#mixslot"); if (!el) return;
      el.innerHTML = mixCard(rows, S, F, null, sector + "|" + (pind || ""), "Business mix" + (pind ? " in " + pind : " in " + sector));
      tidyText(el);
    });

    const pts = rows.filter((c) => typeof c.metrics[xKey] === "number" && typeof c.metrics[yKey] === "number")
      .map((c) => ({ label: c.company, x: c.metrics[xKey], y: c.metrics[yKey], onclick: () => go("#companies/" + encodeURIComponent(c.company)) }));
    if (pts.length >= 2) scatterChart($("#c-sc"), pts, MET[xKey][0] + " (" + MET[xKey][1] + ")", MET[yKey][0] + " (" + MET[yKey][1] + ")");
    else $("#c-sc").innerHTML = `<div class="m" style="padding:30px 0">Needs at least two companies with both figures.</div>`;

    const drawRank = () => {
      const k = $("#rk").value;
      const rr = rows.filter((c) => typeof c.metrics[k] === "number").sort((a, b) => b.metrics[k] - a.metrics[k])
        .map((c) => ({ label: c.company, value: c.metrics[k], flag: c.unchecked.includes(k), onclick: () => go("#companies/" + encodeURIComponent(c.company)) }));
      if (rr.length) { rankChart($("#c-rk"), rr, MET[k][1]); $("#t-rk").innerHTML = tableView(["Company", MET[k][0]], rr.map((r) => [r.label, r.value])); }
      else { $("#c-rk").innerHTML = `<div class="m">No company stated this figure.</div>`; $("#t-rk").innerHTML = ""; }
    };
    const drawMarket = () => {
      const gRows = Object.entries(guid).sort((a, b) => Object.values(b[1]).reduce((x, y) => x + y, 0) - Object.values(a[1]).reduce((x, y) => x + y, 0)).slice(0, 14)
        .map(([s, parts]) => ({ label: s, parts: { Raised: parts.raised || 0, Maintained: parts.maintained || 0, Cut: parts.cut || 0 }, onclick: () => go("#peers/" + encodeURIComponent(s)) }));
      const gKeys = [{ key: "Raised", color: cssv("--pos") }, { key: "Maintained", color: cssv("--neu") }, { key: "Cut", color: cssv("--neg") }];
      if (gRows.length) { stackChart($("#c-gd"), gRows, gKeys); $("#t-gd").innerHTML = tableView(["Sector", "Raised", "Maintained", "Cut"], gRows.map((r) => [r.label, r.parts.Raised, r.parts.Maintained, r.parts.Cut])); }
      else $("#c-gd").innerHTML = `<div class="m">No guidance changes recorded yet.</div>`;
      const sRows = Object.entries(shift).sort((a, b) => (b[1].pos + b[1].neg + b[1].neu) - (a[1].pos + a[1].neg + a[1].neu)).slice(0, 14)
        .map(([s, t]) => ({ label: s, pos: t.pos, neg: t.neg, neu: t.neu, total: t.pos + t.neg + t.neu, onclick: () => go("#peers/" + encodeURIComponent(s)) }));
      if (sRows.length) { divergingChart($("#c-sh"), sRows); $("#t-sh").innerHTML = tableView(["Sector", "Better", "Worse", "Same"], sRows.map((r) => [r.label, r.pos, r.neg, r.neu])); }
      else $("#c-sh").innerHTML = `<div class="m">Fills in as companies are compared with last quarter.</div>`;
    };
    $("#rk").onchange = drawRank;
    drawRank();
    drawMarket();
  }

  async function pageTab(name) {
    if (!IDX.briefs.length) { view.innerHTML = empty("Nothing yet."); return; }
    const b = await withTabs(currentBrief && currentBrief.date === (current || latest()) ? currentBrief : await getBrief(current || latest()));
    currentBrief = b; current = b.date;
    const t = (b.tabs || []).find((x) => x.name === name);
    if (!t || !t.stories.length) { view.innerHTML = empty(`No ${esc(name)} stories in this edition.`); return; }
    view.innerHTML = `<h1>${esc(t.name)}</h1>
      <div class="sub">${esc(b.label)} · ${fmt(t.stats.articles || 0)} articles from ${plural(t.stats.feeds || 0, "feed")} → ${plural(t.stats.stories || 0, "story")}</div>
      <div class="grid g2 tabg" style="align-items:start">
        ${t.html ? `<div class="card md">${t.one ? `<p><b>${t.one}</b></p>` : ""}<div id="tw">${t.html}</div></div>` : ""}
        <div class="card"><h2>${t.stories.some((x) => x.kind) ? "Stories <span class='m'>India launches, reviews and open source first</span>" : "Most-covered stories <span class='m'>tap for all sources</span>"}</h2>
          ${t.stories.some((x) => x.kind) ? `<div class="tk-chips" id="tkk"></div>` : ""}<div id="tl"></div></div></div>`;
    if (!t.stories.some((x) => x.kind)) { storyFeed($("#tl"), t.stories, { ph: "Search " + t.name.toLowerCase() + " stories", page: 12 }); return; }
    const ORDER = ["Mini PC", "Launch", "Review", "Open source", "Deal", "Leak", "News"];
    const LBL = { "Mini PC": "Mini PCs", Launch: "Launches", Review: "Reviews & comparisons", "Open source": "Open source & tools", Deal: "Deals", Leak: "Leaks & rumours", News: "Other news" };
    const n = {}; t.stories.forEach((x) => { n[x.kind] = (n[x.kind] || 0) + 1; });
    let k = store.get("techkind", "");
    const draw = () => {
      $("#tkk").innerHTML = `<button class="tk-chip ${!k ? "on" : ""}" data-k="">All <span class="m">${t.stories.length}</span></button>` +
        ORDER.filter((x) => n[x]).map((x) => `<button class="tk-chip ${k === x ? "on" : ""}" data-k="${esc(x)}">${LBL[x]} <span class="m">${n[x]}</span></button>`).join("");
      $("#tkk").querySelectorAll("button").forEach((b2) => b2.onclick = () => { k = b2.dataset.k; store.set("techkind", k); draw(); });
      storyFeed($("#tl"), t.stories.filter((x) => !k || x.kind === k), { ph: "Search " + t.name.toLowerCase() + " stories", page: 12, keep: true });
    };
    draw();
  }

  /** Week ahead: what can move Indian stocks in the next two weeks (shown on Today). */
  function renderWeekAhead(host, upc = [], src) {
    const T = (src || window.DESK_TRACK || window.DESK_WA || {}).trackers || {};
    const today = new Date().toISOString().slice(0, 10);
    const ahead = new Date(); ahead.setDate(ahead.getDate() + 14);
    const aheadS = ahead.toISOString().slice(0, 10);
    // agenda: India policy & data, global data, foreign companies with Indian links, big Indian companies
    const KIND = { "india-policy": ["India policy", "--s1"], "india-data": ["India data", "--s3"], global: ["Global", "--s2"],
      "global-co": ["Global company", "--s4"], company: ["Company", "--s5"], milestone: ["Milestone", "--s6"] };
    const NIFTY = ["Reliance Industries", "HDFC Bank", "ICICI Bank", "Infosys", "Tata Consultancy Services", "Bharti Airtel", "ITC", "State Bank of India",
      "Larsen & Toubro", "Kotak Mahindra Bank", "Axis Bank", "Hindustan Unilever", "Bajaj Finance", "Bajaj Finserv", "Maruti Suzuki", "Mahindra & Mahindra",
      "Sun Pharmaceutical", "HCL Technologies", "Titan Company", "Asian Paints", "UltraTech Cement", "NTPC", "Power Grid Corporation", "Tata Motors",
      "Tata Steel", "JSW Steel", "Hindalco Industries", "Oil & Natural Gas", "ONGC", "Coal India", "Adani Ports", "Adani Enterprises", "Nestle India", "Wipro",
      "Tech Mahindra", "Cipla", "Dr. Reddy's Laboratories", "Dr Reddys Laboratories", "Grasim Industries", "Eicher Motors", "Hero MotoCorp", "Bajaj Auto",
      "Shriram Finance", "Trent", "Bharat Electronics", "SBI Life Insurance", "HDFC Life Insurance", "Apollo Hospitals", "Tata Consumer Products",
      "IndusInd Bank", "Jio Financial Services", "Eternal", "Zomato", "InterGlobe Aviation", "Max Healthcare", "Hindustan Aeronautics", "Bajaj Housing",
      "Vedanta", "Hindustan Zinc", "DLF", "Avenue Supermarts", "Varun Beverages", "Godrej Consumer", "Britannia Industries", "Pidilite", "Siemens", "ABB India",
      "Divi's Laboratories", "LTIMindtree", "Adani Green", "Adani Power", "Tata Power", "Bank of Baroda", "Punjab National Bank", "Canara Bank", "LIC", "Life Insurance Corporation"]
      .map((x) => norm(x));
    const big = (n) => isWatch(n) || NIFTY.some((x) => { const y = norm(n); return y === x || (y.startsWith(x) && /^(ltd|limited|corp|corporation|co|company|india)?$/.test(y.slice(x.length))); });
    const guessKind = (w) => /\b(rbi|sebi|gst|government|ministry|cabinet|parliament|budget|niti|irdai|trai|policy|auction|repo)\b/i.test(w) && !/\b(us|fed|ecb|usda|china|japan)\b/i.test(w) ? "india-policy"
      : /\b(fed|fomc|us |usda|ecb|boj|china|opec|nasdaq|wall street|treasury)\b/i.test(w + " ") ? "global"
      : /\b(cpi|wpi|inflation|gdp|iip|pmi|trade data|muhurat|holiday|expiry|trading session)\b/i.test(w) ? "india-data" : "company";
    const tok = (t) => new Set(t.toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter((w) => w.length > 2));
    const same = (a, b) => { const x = tok(a), y = tok(b); let n = 0; x.forEach((w) => { if (y.has(w)) n++; }); return n / Math.max(1, Math.min(x.size, y.size)) >= 0.6; };
    const items = [];
    (T.agenda || []).filter((e) => e.when >= today && e.when <= aheadS).forEach((e) => items.push(e));
    // news events: only things still ahead of the day they were reported (otherwise it's the news itself)
    // the cleaned list (repeats merged, non-events dropped, labels fixed by AI) when there is one, else the raw items
    (T.events_clean || T.events || []).filter((e) => e.when >= today && e.when <= aheadS && e.what && e.when > (e.date || "")).forEach((e) => {
      if (e.kind === "company" && !big(e.what) && !(e.impact || "").length) return;
      if (!e.kind && /results?\b/i.test(e.what) && !big(e.what)) return;   // older facts: skip small-company results
      if (items.some((x) => x.when === e.when && same(x.what, e.what))) return;
      // the news confirms a usual-date release (e.g. "retail inflation data" = CPI): keep one line, now with a source
      const SYN = [/cpi|retail inflation|consumer price/i, /wpi|wholesale/i, /iip|industrial (output|production)/i, /trade (data|deficit)|exports/i, /gdp/i, /pmi/i, /auto sales/i];
      const g = SYN.find((r) => r.test(e.what));
      const u = g && /^india/.test(guessKind(e.what)) && items.find((x) => x.usual && x.when === e.when && g.test(x.what));
      if (u) { u.usual = false; u.link = e.link; return; }
      items.push(Object.assign({}, e, { kind: e.kind || guessKind(e.what) }));
    });
    // government decisions go into the same day columns: decided ones on the day (earlier ones in "Recently decided"),
    // pending Cabinet items on the next Wednesday (its usual day), other pending ones under "Coming up - no date yet"
    const wkd = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
    const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const nextDayL = (n) => { const d = new Date(today + "T00:00"); for (let i = 0; i < 8; i++) { if (d.getDay() === n) return iso(d); d.setDate(d.getDate() + 1); } return ""; };
    (T.policy_clean || T.policy || []).forEach((r) => {  // cleaned: one line per decision
      const body = /ministry name|^-?$/i.test(r.body || "") ? "Govt" : r.body;
      const e = { pol: 1, kind: "india-policy", status: r.status, body, what: r.what, sectors: r.sectors, cos: r.cos || [], link: r.link, when_txt: r.when_txt };
      if (r.status === "decided") { e.when = r.date >= today ? today : "_recent"; items.push(e); return; }
      if (r.status !== "pending") return;
      const day = wkd.findIndex((w) => (r.when_txt || "").toLowerCase().includes(w));
      e.when = day >= 0 ? nextDayL(day) : /cabinet|ccea/i.test(body) ? nextDayL(3) : "_soon";
      if (e.when && e.when !== "_soon" && e.when > aheadS) e.when = "_soon";
      items.push(e);
    });
    const shortD = (d) => new Date(d + "T00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" });
    upc.forEach((x) => {
      if (x.k === "results" && x.d >= today && x.d <= aheadS) {
        if (!items.some((y) => y.when === x.d && y.co === x.name)) items.push({ kind: "company", co: x.name, what: "results", impact: x.t, when: x.d });
      } else if (x.k === "due" && x.d) {
        if (x.d < today) return;
        items.push({ kind: "milestone", co: x.name, what: x.t, hot: x.hot, when: x.d <= aheadS ? x.d : "_later", by: x.d });
      } else if (x.k === "decision") {
        if (items.some((y) => y.pol && same(y.what, x.t))) return;
        items.push({ pol: 1, kind: "india-policy", status: "pending", body: x.name, what: x.t, sectors: "", cos: x.cos || [], when: "_soon" });
      }
    });
    const cal = (T.calendar || []).filter((e) => e.when >= today && e.when <= aheadS);
    const daysA = [...new Set(items.map((e) => e.when).concat(cal.map((e) => e.when)))].sort((a, b) => (a[0] === "_") - (b[0] === "_") || a.localeCompare(b))
      .sort((a, b) => (a === "_recent" ? -1 : b === "_recent" ? 1 : 0));
    // "no date yet" right after today
    const iS = daysA.indexOf("_soon"); if (iS >= 0) { daysA.splice(iS, 1); daysA.splice(daysA[0] === "_recent" ? 2 : 1, 0, "_soon"); }
    const iL = daysA.indexOf("_later"); if (iL >= 0) { daysA.splice(iL, 1); daysA.push("_later"); }  // beyond two weeks: last
    const secs = (t) => esc(t || "").replace(/([^,;]+?)\s*\+/g, '<span class="up">$1 ▲</span>').replace(/([^,;]+?)\s*[-−–]\s*(?=,|;|$)/g, '<span class="dn">$1 ▼</span>');
    const polLine = (e) => `<div class="ag"><span class="kc" style="background:var(--s1)">${e.status === "decided" ? "Decided" : "Pending"}</span>
      <span class="chip">${esc(e.body || "Govt")}</span> <b>${esc(e.what)}</b>${e.status === "pending" && e.when_txt ? ` <span class="m">· ${esc(e.when_txt)}</span>` : ""}
      ${e.link ? ` <a class="m" href="${esc(e.link)}" target="_blank" rel="noopener">source</a>` : ""}
      ${e.sectors ? `<div class="m">→ ${secs(e.sectors)}</div>` : ""}${e.cos.length ? `<div class="m">${e.cos.map((c) => `<a href="#companies/${encodeURIComponent(c)}">${esc(c)}</a>`).join(", ")}</div>` : ""}</div>`;
    const kf = store.get("wakind", "");
    host.innerHTML = `<div class="card"><h2>Week ahead <span class="m">next two weeks · what can move Indian stocks · scroll sideways for later days</span></h2>
        <div class="filters seg" id="wak">${[["", "All"], ["india", "India policy & data"], ["global", "Global"], ["co", "Companies"], ["due", "Company milestones"]].map(([k, l]) => `<button data-k="${k}" class="${k === kf ? "on" : ""}">${l}</button>`).join("")}</div>
        <div id="wal"></div></div>`;
    const drawAgenda = () => {
      const k = store.get("wakind", "");
      const keep = (e) => !k || (k === "india" ? /^india/.test(e.kind) : k === "global" ? e.kind === "global" : k === "due" ? e.kind === "milestone" : /co|company/.test(e.kind));
      const rows = daysA.map((d) => {
        const e1 = items.filter((e) => e.when === d && keep(e)).sort((a, b) => (a.by || a.time || "").localeCompare(b.by || b.time || ""));
        const c1 = !k || k === "co" ? cal.filter((e) => e.when === d) : [];
        const bigCos = c1.filter((c) => big(c.company)), rest = c1.length - bigCos.length;
        if (!e1.length && !bigCos.length) return "";
        const nice = d === "_recent" ? "Recently decided <span class='m'>last 10 days</span>" : d === "_soon" ? "Awaited <span class='m'>date not fixed</span>"
          : d === "_later" ? "Due later <span class='m'>companies' own target dates</span>"
          : esc(new Date(d + "T00:00").toLocaleDateString("en-IN", { weekday: "short", day: "2-digit", month: "short" }));
        return `<div class="wcol${d[0] === "_" ? " wpol" : ""}"><div class="wd">${nice}</div><div>
          ${e1.map((e) => e.pol ? polLine(e) : `<div class="ag"><span class="kc" style="background:var(${(KIND[e.kind] || KIND.company)[1]})">${(KIND[e.kind] || KIND.company)[0]}</span>
            ${e.co ? `<b><a href="#companies/${encodeURIComponent(e.co)}">${esc(e.co)}</a></b>${e.hot ? ' <span class="chip">on the radar</span>' : ""}${e.by ? ` <span class="m">· by ${shortD(e.by)}</span>` : ""}
              ${e.what === "results" ? " <b>results</b>" : `<div class="m">${esc(e.what)}</div>`}` : `<b>${esc(e.what)}</b>`}${e.time ? ` <span class="m">${esc(e.time)}</span>` : ""}${e.usual ? ` <span class="m" title="Usual release day - can shift by a day or two">(usual date)</span>` : ""}
            ${e.link ? ` <a class="m" href="${esc(e.link)}" target="_blank" rel="noopener">source</a>` : ""}
            ${e.impact ? `<div class="m">→ ${esc(e.impact)}</div>` : ""}</div>`).join("")}
          ${bigCos.length ? `<div class="ag"><span class="kc" style="background:var(--s5)">Results</span> <b>${bigCos.map((c) => `<a href="#companies/${encodeURIComponent(c.company)}">${esc(c.company)}</a>`).join(", ")}</b>${rest > 0 ? ` <span class="m">+ ${rest} smaller companies</span>` : ""}</div>` : ""}
        </div></div>`;
      }).join("");
      $("#wal").innerHTML = rows ? `<div class="wstrip">${rows}</div>` : `<div class="m">Nothing on the agenda for this filter yet.</div>`;
    };
    drawAgenda();
    $("#wak").onclick = (e) => { const b2 = e.target.closest("button"); if (!b2) return; store.set("wakind", b2.dataset.k);
      $("#wak").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b2)); drawAgenda(); };
  }

  /** Week / month / quarter reviews - the long memory of the market story. */
  /** Hard numbers for a review period: the main indices, sector leaders / laggards, commodities, rupee, yields. */
  function scoreStrip(sc) {
    if (!sc || !sc.length) return "";
    const by = Object.fromEntries(sc.map((x) => [x.n, x]));
    const chg = (x) => x.u === "%" ? `${x.d >= 0 ? "+" : ""}${Math.round(x.d * 100)} bps` : `${x.c >= 0 ? "+" : ""}${x.c.toFixed(1)}%`;
    const cls = (x) => (x.n === "US dollar / rupee" || x.u === "%" ? -x.d : x.c) >= 0 ? "up" : "dn";
    const tile = (x, label) => x ? `<div class="rv-t"><div class="m">${esc(label || x.n)}</div><b>${fmt(x.v)}</b> <span class="${cls(x)}">${chg(x)}</span></div>` : "";
    const sect = sc.filter((x) => /^Nifty /.test(x.n) && !/^Nifty (50|Midcap|Smallcap|PSE)/.test(x.n)).sort((a, b) => b.c - a.c);
    const bar = (x) => `<div class="rv-b"><span>${esc(x.n.replace("Nifty ", ""))}</span><i class="${x.c >= 0 ? "up" : "dn"}" style="width:${Math.min(100, Math.abs(x.c) * 8)}%"></i><span class="${x.c >= 0 ? "up" : "dn"}">${chg(x)}</span></div>`;
    return `<div class="rv-sc"><div class="rv-tiles">${tile(by["Nifty 50"])}${tile(by["Nifty Midcap 150"], "Midcap 150")}${tile(by["Nifty Smallcap 250"], "Smallcap 250")}
        ${tile(by["US dollar / rupee"], "₹ per $ (down = rupee stronger)")}${tile(by["Brent crude"])}${tile(by.Gold)}${tile(by["US 10-year yield"])}${tile(by["S&P 500"])}</div>
      ${sect.length ? `<div class="rv-sec"><div class="m">Sector indices, best to worst</div>${sect.map(bar).join("")}</div>` : ""}</div>
      <div class="m rv-note">Closing prices over the period - computed, not written by AI.</div>`;
  }

  function renderReviews(host, W) {
    const sets = { week: (W.reviews || []).map((r) => ({ key: r.end, label: `${r.start} to ${r.end}`, one: r.one, html: r.html, sc: r.sc })),
      month: [...(W.mtd && !(W.monthly || []).some((m) => m.key === W.mtd.key) ? [W.mtd] : []), ...(W.monthly || [])], quarter: W.quarterly || [] };
    if (!sets.week.length && !sets.month.length) { host.innerHTML = ""; return; }
    let kind = store.get("revkind", "week"); if (!sets[kind].length) kind = "week";
    const draw = (i) => {
      const list = sets[kind], r = list[i] || list[0];
      host.innerHTML = `<div class="card md"><h2>In review</h2>
        <div class="filters seg" id="revk">${[["week", "Week"], ["month", "Month"], ["quarter", "Quarter"]].filter(([k]) => sets[k].length)
          .map(([k, l]) => `<button data-k="${k}" class="${k === kind ? "on" : ""}">${l}</button>`).join("")}
          ${list.length > 1 ? `<select id="revp">${list.map((x, j) => `<option value="${j}" ${j === i ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</select>` : ""}</div>
        ${r ? `${r.live ? `<div class="m">Running review of the month - rewritten each Sunday after the week in review; the full review follows when the month ends.</div>` : ""}
          ${r.one ? `<p><b>${esc(r.one)}</b></p>` : ""}${scoreStrip(r.sc)}${r.html}` : `<div class="m">None yet.</div>`}</div>`;
      $("#revk").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; kind = b.dataset.k; store.set("revkind", kind); draw(0); };
      if ($("#revp")) $("#revp").onchange = (e) => draw(Number(e.target.value));
    };
    draw(0);
  }

  /* ------------------------------------------------------------ notes (kept in this browser; export / import to move them) */
  const getNotes = () => store.get("notes", []);
  const putNotes = (list) => store.set("notes", list);
  let noteCtx = null, notePick = "";
  function pageContext() {
    const h = location.hash || "#today";
    const h1 = (view.querySelector("h1") || {}).textContent || "";
    let company = "";
    const m = /^#companies\/(.+)$/.exec(h);
    if (m) company = decodeURIComponent(m[1]);
    let label = h1, link = h;
    if (!pop.hidden) { const t = pop.querySelector("h2, .t, b"); if (t) label = "Story: " + t.textContent.trim().slice(0, 120); }
    return { label: label.trim() || h, link, company };
  }
  function openNote(prefill = {}) {
    noteCtx = Object.assign(pageContext(), prefill);
    $("#nctx").textContent = "From: " + noteCtx.label;
    const q = (prefill.quote != null ? prefill.quote : notePick).trim();
    $("#nquote").hidden = !q; $("#nquote").textContent = q;
    noteCtx.quote = q;
    $("#ntext").value = prefill.text || "";
    $("#nco").value = noteCtx.company || "";
    $("#notepanel").hidden = false;
    setTimeout(() => $("#ntext").focus(), 50);
  }
  function closeNote() { $("#notepanel").hidden = true; noteCtx = null; notePick = ""; }
  const grabSel = () => { const t = String(window.getSelection ? window.getSelection() : "").trim(); if (t) notePick = t.slice(0, 1500); };
  $("#notebtn").addEventListener("mousedown", grabSel);
  $("#notebtn").addEventListener("touchstart", grabSel, { passive: true });
  $("#notebtn").addEventListener("click", () => openNote());
  $("#ncancel").addEventListener("click", closeNote);
  $("#notepanel").addEventListener("click", (e) => { if (e.target.id === "notepanel") closeNote(); });
  $("#nsave").addEventListener("click", () => {
    const text = $("#ntext").value.trim();
    if (!text && !noteCtx.quote) { closeNote(); return; }
    const list = getNotes();
    if (noteCtx.id) {
      const n = list.find((x) => x.id === noteCtx.id);
      if (n) { n.text = text; n.company = $("#nco").value.trim(); n.edited = new Date().toISOString(); }
    } else {
      list.unshift({ id: Date.now().toString(36), at: new Date().toISOString(), text, quote: noteCtx.quote || "",
        label: noteCtx.label, link: noteCtx.link, company: $("#nco").value.trim() });
    }
    putNotes(list);
    closeNote();
    if (/^#(notes|companies\/)/.test(location.hash)) route();
  });
  const noteHtml = (n, showCo = true) => `<div class="note" data-id="${esc(n.id)}">
      <div class="m">${esc(new Date(n.at).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }))}
        · <a href="${esc(n.link)}">${esc(n.label || n.link)}</a>${showCo && n.company && n.company !== n.label ? ` · <a href="#companies/${encodeURIComponent(n.company)}">${esc(n.company)}</a>` : ""}</div>
      ${n.quote ? `<blockquote>${esc(n.quote)}</blockquote>` : ""}${n.text ? `<div class="nt">${esc(n.text).replace(/\n/g, "<br>")}</div>` : ""}
      <div class="nact"><button data-edit="${esc(n.id)}">Edit</button> <button data-del="${esc(n.id)}">Delete</button></div></div>`;
  function bindNoteActions(root) {
    root.querySelectorAll("[data-edit]").forEach((b) => b.onclick = () => {
      const n = getNotes().find((x) => x.id === b.dataset.edit); if (!n) return;
      openNote({ id: n.id, text: n.text, quote: n.quote, company: n.company, label: n.label, link: n.link });
    });
    root.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => {
      if (!confirm("Delete this note?")) return;
      putNotes(getNotes().filter((x) => x.id !== b.dataset.del)); route();
    });
  }
  // Watchlist, Search and Notes share one tab ("My desk"); a small switch on top moves between them
  const deskBar = (on) => `<div class="filters seg deskbar">${[["watchlist", "★ Watchlist"], ["search", "🔍 Search"], ["notes", "✎ Notes"]]
    .map(([k, l]) => `<button class="${k === on ? "on" : ""}" data-go="#${k}">${l}</button>`).join("")}</div>`;

  function pageNotes() {
    const all = getNotes();
    const cos = [...new Set(all.map((n) => n.company).filter(Boolean))].sort();
    view.innerHTML = `${deskBar("notes")}<h1>Notes</h1><div class="sub">${plural(all.length, "note")} · saved in this browser - use Export / Import to move them between your tablet and laptop</div>
      <div class="filters"><input type="search" id="nq" placeholder="Search your notes">
        <select id="nc"><option value="">All companies</option>${cos.map((c) => `<option>${esc(c)}</option>`).join("")}</select>
        <button class="primary" id="nnew">✎ New note</button> <button id="nexp">Export</button> <button id="nmd">Copy as text</button>
        <label class="btnlike">Import<input type="file" id="nimp" accept=".json" hidden></label></div>
      <div class="card" id="nl"></div>`;
    const draw = () => {
      const q = $("#nq").value.toLowerCase(), c = $("#nc").value;
      const xs = all.filter((n) => (!c || n.company === c) && (!q || (n.text + " " + n.quote + " " + n.label + " " + n.company).toLowerCase().includes(q)));
      $("#nl").innerHTML = xs.map((n) => noteHtml(n)).join("") || `<div class="m">${all.length ? "Nothing matches." : "No notes yet. Tap ✎ Note (bottom right) on any page - select some text first to quote it."}</div>`;
      bindNoteActions($("#nl"));
    };
    $("#nq").oninput = draw; $("#nc").onchange = draw; draw();
    $("#nnew").onclick = () => openNote();
    $("#nexp").onclick = () => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(getNotes(), null, 1)], { type: "application/json" }));
      a.download = "market-desk-notes-" + new Date().toISOString().slice(0, 10) + ".json"; a.click();
    };
    $("#nmd").onclick = async () => {
      const md = getNotes().map((n) => `## ${n.at.slice(0, 10)} · ${n.company || n.label}\n${n.quote ? "> " + n.quote.replace(/\n/g, "\n> ") + "\n\n" : ""}${n.text}`).join("\n\n");
      try { await navigator.clipboard.writeText(md); $("#nmd").textContent = "Copied ✓"; } catch (e) { alert("Couldn't copy - use Export instead."); }
    };
    $("#nimp").onchange = async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try {
        const inc = JSON.parse(await f.text()), have = getNotes(), ids = new Set(have.map((n) => n.id));
        const merged = have.concat(inc.filter((n) => n && n.id && !ids.has(n.id))).sort((a, b) => (a.at < b.at ? 1 : -1));
        putNotes(merged); alert(`Imported ${merged.length - have.length} notes.`); route();
      } catch (err) { alert("That file isn't a Market Desk notes export."); }
    };
  }

  /* ------------------------------------------------------------ search & themes */
  async function getSearch() {
    if (!window.DESK_SEARCH) { try { await loadScript("data/search.js"); } catch (e) { window.DESK_SEARCH = { tl: [], themes: {} }; } }
    return window.DESK_SEARCH;
  }
  // a few words the market writes several ways
  const SYN = [["lfp", "lithium iron phosphate"], ["data centre", "data center", "datacenter"], ["ev", "electric vehicle"],
    ["capex", "capital expenditure"], ["semiconductor", "semicon", "chip"], ["green hydrogen", "electrolyser", "electrolyzer"],
    ["bess", "battery energy storage"], ["cdmo", "contract development"], ["glp-1", "glp1", "semaglutide", "obesity"],
    ["pli", "production linked incentive"], ["transformer", "transformers"], ["solar", "photovoltaic", "pv module"]];
  const expandQ = (q) => { const l = q.toLowerCase().trim(); const g = SYN.find((x) => x.includes(l)); return g ? g : [l]; };
  const THEME_KEYS = [["Battery materials & cells", /battery|lfp|cathode|anode|electrolyte|cell/i], ["EV & two-wheelers", /\bev\b|electric vehicle|two-wheeler/i],
    ["Solar manufacturing", /solar/i], ["Data centres & AI infrastructure", /data cent|ai infra/i], ["Semiconductors & electronics manufacturing", /semicon|electronics/i],
    ["Power T&D, transformers & cables", /t&d|transformer|cable|transmission/i], ["Defence", /defen[cs]e/i], ["Railways", /rail/i], ["Nuclear", /nuclear/i],
    ["Green hydrogen & ammonia", /hydrogen|ammonia/i], ["Specialty chemicals & fluorochemicals", /chemical|fluoro/i], ["Pharma CDMO, peptides & biologics", /cdmo|peptide|biolog/i],
    ["GLP-1 & obesity drugs", /glp|obesity/i], ["M&A & consolidation", /m&a|acqui|merger|consolidat/i], ["Debt reduction & fund-raising", /debt|fund/i],
    ["Legal & regulatory", /legal|regulat/i], ["Capacity expansion (other)", /capacity/i]];
  const themeOf = (t) => { if (!t) return ""; const m = /^other:\s*(.+)$/i.exec(t); if (m) return m[1].trim(); const k = THEME_KEYS.find(([, r]) => r.test(t)); return k ? k[0] : t; };
  const highlight = (txt, terms) => { let h = esc(txt); terms.forEach((w) => { if (w.length > 1) h = h.replace(new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "ig"), "<mark>$1</mark>"); }); return h; };
  const snippet = (text, term, n = 160) => { const i = text.toLowerCase().indexOf(term); if (i < 0) return text.slice(0, n * 2); const a = Math.max(0, i - n); return (a ? "…" : "") + text.slice(a, i + term.length + n) + "…"; };

  async function pageSearch(q0) {
    q0 = q0 || store.get("lastq", "");
    view.innerHTML = `${deskBar("search")}<h1>Search</h1><div class="sub">Everything on file: concall summaries, investor decks, pivots, results, orders, broker calls, company timelines and recent news</div>
      <div class="filters"><input type="search" id="sq" placeholder="e.g. LFP, data centre, transformer capacity, GLP-1, Bloom Energy" value="${esc(q0)}" style="flex:1"></div>
      <div id="sres"></div>`;
    const run = async () => {
      const q = $("#sq").value.trim(); store.set("lastq", q);
      if (q.length < 2) { $("#sres").innerHTML = `<div class="m">Type a word or phrase - a technology, product, customer, place or company.</div>`; return; }
      $("#sres").innerHTML = `<div class="m">Searching…</div>`;
      const terms = expandQ(q), hit = (t) => { const l = (t || "").toLowerCase(); return terms.find((w) => l.includes(w)); };
      // the full text of every concall and deck is a big file: answer from everything else first, then add it
      const full = !!window.DESK_CCTEXT;
      const [S, cc] = await Promise.all([getSearch(), getConcalls(), window.DESK_CONEWS ? null : loadScript("data/conews.js").catch(() => { window.DESK_CONEWS = {}; })]);
      window.DESK_CONEWS = window.DESK_CONEWS || {};
      const TX = full ? window.DESK_CCTEXT : {};
      if (!full) ccText().then(() => { if ($("#sq") && $("#sq").value.trim() === q) run(); }).catch(() => {});
      const P = window.DESK_PRES || (await getPres());
      const byCo = {};
      const add = (co, h) => { const k = Object.keys(byCo).find((x) => sameCo(x, co)) || co; (byCo[k] = byCo[k] || []).push(h); };
      // concall summaries (latest per company first)
      cc.calls.forEach((c) => { const t = TX[c.k] || c.one || ""; const w = hit(t) || hit(c.company); if (w) add(c.company, { k: "Concall " + c.quarter, d: c.date, s: snippet(t, w), l: "#companies/" + encodeURIComponent(c.company), w }); });
      // deck summaries
      P.forEach((d) => { const t = d.k && TX["d:" + d.k] ? TX["d:" + d.k] : (d.one || ""); const w = hit(t); if (w) add(d.company, { k: "Deck", d: d.when.slice(0, 10), s: snippet(t, w), l: d.pdf, w }); });
      // timeline: pivots, results, orders, broker calls, stories - kept for good
      S.tl.forEach(([co, k, d, t, l]) => { if (k === "concall" || k === "deck") return; const w = hit(t); if (w) add(co, { k: { pivot: "Pivot", result: "Results", order: "Order", broker: "Broker", story: "Price story" }[k] || k, d, s: t, l: fixLink(l), w }); });
      // recent news headlines
      Object.entries(window.DESK_CONEWS).forEach(([co, list]) => list.forEach((m) => { const w = hit(m.t); if (w) add(co, { k: "News", d: m.d, s: m.t, l: "", w }); }));
      const cos = Object.entries(byCo).map(([co, hs]) => {
        const seen = new Set(); hs = hs.filter((h) => { const key = h.k + h.s.slice(0, 60); if (seen.has(key)) return false; seen.add(key); return true; });
        return { co, hs: hs.sort((a, b) => (a.d < b.d ? 1 : -1)), kinds: new Set(hs.map((h) => h.k.split(" ")[0])).size, last: hs.reduce((m, h) => (h.d > m ? h.d : m), "") };
      }).sort((a, b) => b.kinds - a.kinds || (a.last < b.last ? 1 : -1));
      const th = Object.keys(S.themes || {}).filter((t) => terms.some((w) => t.toLowerCase().includes(w) || themeOf(t).toLowerCase().includes(w)));
      $("#sres").innerHTML = `<div class="sub">${plural(cos.length, "company")} mention <b>${esc(terms.join(" / "))}</b>${full ? "" : ` · <span class="m">adding matches from full concall and deck text…</span>`}${th.length ? ` · theme: ${th.map((t) => `<a href="#trackers/themes" data-theme="${esc(themeOf(t))}">${esc(themeOf(t))}</a>`).join(", ")}` : ""}</div>
        ${cos.length > 1 ? `<div class="card"><h2>Who's in it <span class="m">tap a name to jump</span></h2><div class="chips">${cos.slice(0, 60).map((c, i) => `<a class="chip link" href="#" data-jump="${i}">${esc(c.co)} <span class="m">${c.hs.length}</span></a>`).join("")}</div></div>` : ""}
        ${cos.slice(0, 80).map((c, i) => `<div class="card" id="sr${i}"><h2><a href="#companies/${encodeURIComponent(c.co)}">${esc(c.co)}</a> <span class="m">${plural(c.hs.length, "mention")}</span></h2>
          ${c.hs.slice(0, 8).map((h) => `<div class="sh"><span class="kc" style="background:var(${h.k === "Pivot" ? "--s5" : h.k.startsWith("Concall") ? "--s1" : h.k === "Deck" ? "--s3" : "--neu"})">${esc(h.k)}</span>
            <span class="m">${esc(h.d)}</span> ${highlight(h.s, terms)} ${h.l ? `<a class="m" href="${esc(h.l)}" ${h.l.startsWith("#") ? "" : 'target="_blank" rel="noopener"'}>open</a>` : ""}</div>`).join("")}
          ${c.hs.length > 8 ? `<div class="m">+ ${c.hs.length - 8} more on the <a href="#companies/${encodeURIComponent(c.co)}">company page</a></div>` : ""}</div>`).join("") || `<div class="card m">Nothing on file mentions that yet.</div>`}`;
      $("#sres").querySelectorAll("[data-jump]").forEach((a) => a.onclick = (e) => { e.preventDefault(); $("#sr" + a.dataset.jump).scrollIntoView({ behavior: "smooth" }); });
      $("#sres").querySelectorAll("[data-theme]").forEach((a) => a.onclick = () => store.set("pivtheme", a.dataset.theme));
    };
    let tmr; $("#sq").oninput = () => { clearTimeout(tmr); tmr = setTimeout(run, 350); };
    $("#sq").focus(); run();
  }

  async function renderThemes(body) {
    const S = await getSearch();
    const groups = {};
    Object.entries(S.themes || {}).forEach(([t, list]) => { const k = themeOf(t); (groups[k] = groups[k] || []).push(...list); });
    const GENERAL = /^(capacity expansion|m&a|debt reduction|legal|other)/i;  // the same as pivot kinds: not a theme of their own
    const all = Object.entries(groups).map(([k, list]) => ({ k, list: list.sort((a, b) => (a.d < b.d ? 1 : -1)), cos: [...new Set(list.map((x) => x.c))] }));
    const rows = all.filter((x) => x.cos.length >= 3 && !GENERAL.test(x.k)).sort((a, b) => b.cos.length - a.cos.length);
    const gen = all.filter((x) => x.cos.length >= 3 && GENERAL.test(x.k)).sort((a, b) => b.cos.length - a.cos.length);
    const small = all.filter((x) => x.cos.length < 3).length;
    if (!rows.length && !gen.length) { body.innerHTML = empty("No themes yet - they build up as pivots are recorded."); return; }
    let sel = store.get("pivtheme", (rows[0] || gen[0]).k); if (![...rows, ...gen].some((x) => x.k === sel)) sel = (rows[0] || gen[0]).k;
    const tile = (x) => `<button class="th-t ${x.k === sel ? "on" : ""}" data-t="${esc(x.k)}"><span>${esc(x.k)}</span><span class="m">${x.cos.length}</span></button>`;
    const draw = () => {
      const r = [...rows, ...gen].find((x) => x.k === sel);
      const byCo = {}; r.list.forEach((x) => { (byCo[x.c] = byCo[x.c] || []).push(x); });
      const line = (x) => `${esc(x.d)} · ${esc(x.t.replace(/^\w[\w&]*:\s*/, ""))}${fixLink(x.l) ? ` <a href="${esc(fixLink(x.l))}" target="_blank" rel="noopener">source</a>` : ""}`;
      body.innerHTML = `<div class="th-wrap">
        <div class="card th-list"><h2>Themes <span class="m">where companies are putting money</span></h2>
          <select id="thsel" class="th-sel">${[...rows, ...gen].map((x) => `<option ${x.k === sel ? "selected" : ""}>${esc(x.k)}</option>`).join("")}</select>
          <div class="th-tiles">${rows.map(tile).join("")}${gen.length ? `<div class="th-h m">General moves</div>${gen.map(tile).join("")}` : ""}
          ${small ? `<div class="m th-note">${small} smaller themes (fewer than 3 companies) are in <a href="#search" id="thsearch">Search</a>.</div>` : ""}</div></div>
        <div class="card th-body"><h2>${esc(sel)} <span class="m">${plural(r.cos.length, "company")} · latest move first</span></h2>
          ${Object.entries(byCo).map(([co, xs]) => `<div class="th-co"><a href="#companies/${encodeURIComponent(co)}"><b>${esc(co)}</b></a>
            <div class="th-ln">${line(xs[0])}</div>
            ${xs.length > 1 ? `<details><summary class="m">${plural(xs.length - 1, "earlier move")}</summary>${xs.slice(1).map((x) => `<div class="th-ln m">${line(x)}</div>`).join("")}</details>` : ""}</div>`).join("")}</div></div>`;
      body.querySelectorAll("[data-t]").forEach((b) => b.onclick = () => { sel = b.dataset.t; store.set("pivtheme", sel); draw(); if (window.innerWidth < 820) $(".th-body").scrollIntoView({ behavior: "smooth" }); });
      $("#thsel").onchange = (e) => { sel = e.target.value; store.set("pivtheme", sel); draw(); };
      if ($("#thsearch")) $("#thsearch").onclick = () => store.set("lastq", "");
    };
    draw();
  }

  /* ------------------------------------------------------------ markets */
  async function pageMarkets() {
    const D = await getTrack();
    const M = (D.markets && D.markets.series) || [], T = D.trackers || {}, WK = (D.weekly && D.weekly.reviews) || [];
    const PER = { "1W": 7, "1M": 30, "3M": 91, "6M": 182, "1Y": 366 };
    let per = store.get("mkper", "3M"); if (!PER[per]) per = "3M";
    const known = new Set(M.map((x) => x.sym));
    let sel = store.get("mksel", ["^NSEI", "BZ=F", "CT=F", "INR=X"]).filter((x) => known.has(x));
    const lastDate = M.reduce((a, x) => (x.pts.length && x.pts[x.pts.length - 1][0] > a ? x.pts[x.pts.length - 1][0] : a), "");
    const startOf = () => { const d = new Date(lastDate || Date.now()); d.setDate(d.getDate() - PER[per]); return d.toISOString().slice(0, 10); };
    const baseAt = (se, from) => { let b = se.pts[0]; for (const p of se.pts) { if (p[0] <= from) b = p; else break; } return b; };
    const chg = (se, from) => { const b = baseAt(se, from), l = se.pts[se.pts.length - 1]; return b && l && b[1] ? (l[1] / b[1] - 1) * 100 : null; };
    const day = (se) => { const n = se.pts.length; return n > 1 ? (se.pts[n - 1][1] / se.pts[n - 2][1] - 1) * 100 : null; };
    const fmtP = (v) => (Math.abs(v) >= 1000 ? fmt(Math.round(v)) : Math.abs(v) >= 10 ? (Math.round(v * 10) / 10).toLocaleString("en-IN") : (Math.round(v * 100) / 100).toString());
    const today = new Date().toISOString().slice(0, 10);
    const groups = [...new Set(M.map((x) => x.group))];

    const gl = await globalData();
    view.innerHTML = `<h1>Markets</h1>
      <div class="sub">Indices, commodities, the rupee and yields${D.markets && D.markets.updated ? " · prices as of " + esc(D.markets.updated.replace("T", " ")) : ""} · tap any tile to add it to the comparison</div>
      <div id="revw"></div>
      ${lmeCard(gl)}
      <div class="filters seg" id="per">${Object.keys(PER).map((k) => `<button class="${k === per ? "on" : ""}" data-p="${k}">${k}</button>`).join("")}</div>
      ${M.length ? `<div class="card"><h2>Compare <span class="m">rebased to 100 at the start of the period</span></h2><div id="mleg"></div><div id="mc"></div></div>
      <div class="card"><h2>Indian sector indices <span class="m">change over ${per} · tap to see that sector's peers</span></h2><div id="ms"></div></div>
      ${groups.filter((g) => g !== "India indices").map((g) => `<div class="card"><h2>${esc(g)}</h2><div class="tiles mk" data-g="${esc(g)}"></div></div>`).join("")}
      <div class="card"><h2>India indices</h2><div class="tiles mk" data-g="India indices"></div></div>` : `<div class="card m">Prices haven't been collected yet - they arrive with the next update.</div>`}`;

    $("#per").onclick = (e) => { const b = e.target.closest("button"); if (b) { store.set("mkper", b.dataset.p); route(); } };
    renderReviews($("#revw"), D.weekly || {});
    if (!M.length) return;
    const from = startOf();
    const color = (i) => cssv(PAL[i % PAL.length]);
    const drawCompare = () => {
      const ss = sel.map((sym) => M.find((x) => x.sym === sym)).filter(Boolean);
      $("#mleg").innerHTML = ss.length ? legend(ss.map((se, i) => [se.name, color(i)])) : `<div class="m">Tap tiles below to compare up to 5 series.</div>`;
      if (!ss.length) { $("#mc").innerHTML = ""; return; }
      const xs = [...new Set(ss.flatMap((se) => se.pts.filter((p) => p[0] >= from).map((p) => p[0])))].sort();
      const series = ss.map((se, i) => {
        const b = baseAt(se, from)[1]; let j = 0, last = null; const raw = [];
        const values = xs.map((d) => {
          while (j < se.pts.length && se.pts[j][0] <= d) { last = se.pts[j][1]; j++; }
          raw.push(last == null ? "" : fmtP(last) + " " + se.unit);
          return last == null ? null : (last / b) * 100;
        });
        return { name: se.name, color: color(i), values, raw };
      });
      indexChart($("#mc"), xs, series, "index");
    };
    drawCompare();
    const idx = M.filter((x) => x.group === "India indices").map((se) => ({ se, v: chg(se, from) })).filter((r) => r.v != null).sort((a, b) => b.v - a.v);
    rankChart($("#ms"), idx.map(({ se, v }) => ({ label: se.name, value: Math.round(v * 10) / 10, color: cssv(v >= 0 ? "--pos" : "--neg"),
      note: se.note ? esc(se.note) : "", onclick: se.note ? () => go("#peers/" + encodeURIComponent(se.note)) : null })), "% over " + per);
    view.querySelectorAll(".tiles.mk").forEach((box) => {
      box.innerHTML = M.filter((x) => x.group === box.dataset.g).map((se) => {
        const c = chg(se, from), d1 = day(se), last = se.pts[se.pts.length - 1];
        const vals = se.pts.filter((p) => p[0] >= from).map((p) => p[1]);
        return `<button class="tile mt ${sel.includes(se.sym) ? "on" : ""}" data-sym="${esc(se.sym)}" title="${esc(se.note || se.name)}">
          <div class="k">${esc(se.name)}</div>
          <div class="v" style="font-size:18px">${fmtP(last[1])} <span class="m" style="font-size:11px">${esc(se.unit)}</span></div>
          <div class="ch"><span class="${pctCls(d1)}">${pct(d1)} 1D</span> · <span class="${pctCls(c)}">${pct(c)} ${per}</span></div>
          ${spark(vals, cssv(c == null || c >= 0 ? "--pos" : "--neg"))}
          ${se.note ? `<div class="nt">${esc(se.note)}</div>` : ""}</button>`;
      }).join("");
    });
    view.querySelectorAll(".tile.mt").forEach((t) => t.addEventListener("click", () => {
      const sym = t.dataset.sym;
      sel = sel.includes(sym) ? sel.filter((x) => x !== sym) : sel.concat(sym).slice(-5);
      store.set("mksel", sel);
      view.querySelectorAll(".tile.mt").forEach((x) => x.classList.toggle("on", sel.includes(x.dataset.sym)));
      redraws.length = 0; drawCompare();
      rankChart($("#ms"), idx.map(({ se, v }) => ({ label: se.name, value: Math.round(v * 10) / 10, color: cssv(v >= 0 ? "--pos" : "--neg"),
        note: se.note ? esc(se.note) : "", onclick: se.note ? () => go("#peers/" + encodeURIComponent(se.note)) : null })), "% over " + per);
    }));
  }

  /* ------------------------------------------------------------ trackers */
  /** Value chains: for each theme, the companies at each layer - the headline owners, the systems makers, and the
   *  component / material makers beneath them (often the quieter compounders). Built from business profiles. */
  // every thread the Top 10 has ever picked, kept for good: when it was identified, how it has moved since
  async function pageDevs(names) {
    if (!window.DESK_HLLOG) { try { await loadScript("data/hllog.js" + CCV, 8000); } catch (e) { window.DESK_HLLOG = { items: [] }; } }
    const L = window.DESK_HLLOG || { items: [] };
    const st = store.get("devs", { q: "", show: "all", dir: "", lim: 30 });
    const day = (d) => d ? new Date(d + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "2-digit" }) : "";
    const DIR = { up: ["▲ upside", "pos"], down: ["▼ risk", "neg"], watch: ["● watch", ""] };
    const pc = (v) => v == null ? "–" : `<span class="${v >= 0 ? "pos" : "neg"}">${v > 0 ? "+" : ""}${v}%</span>`;
    view.innerHTML = `<h1>Trackers</h1>
      <div class="sub">Every thread the Top 10 has picked, kept for good${L.latest ? " · list of " + esc(day(L.latest)) : ""} · newest first · prices from Yahoo, check before acting</div>
      <div class="cotabs">${Object.keys(names).map((k) => `<button data-go="#trackers/${k}" class="${k === "devs" ? "on" : ""}">${names[k]}</button>`).join("")}</div>
      <div class="filters"><input type="search" id="dq" placeholder="Search thread or company" value="${esc(st.q)}">
        <select id="dshow"><option value="all">All threads</option><option value="on" ${st.show === "on" ? "selected" : ""}>On today's list</option><option value="off" ${st.show === "off" ? "selected" : ""}>Off the list</option></select>
        <select id="ddir"><option value="">Any direction</option><option value="up" ${st.dir === "up" ? "selected" : ""}>Upside</option><option value="down" ${st.dir === "down" ? "selected" : ""}>Risk</option><option value="watch" ${st.dir === "watch" ? "selected" : ""}>Watch</option></select></div>
      <div id="dbody"></div>`;
    const draw = () => {
      Object.assign(st, { q: $("#dq").value, show: $("#dshow").value, dir: $("#ddir").value });
      store.set("devs", st);
      const q = st.q.toLowerCase();
      const rows = (L.items || []).filter((e) => (st.show === "all" || (st.show === "on") === !!e.on) && (!st.dir || e.dir === st.dir)
        && (!q || e.name.toLowerCase().includes(q) || (e.cos || []).some((c) => c.name.toLowerCase().includes(q))));
      if (!rows.length) { $("#dbody").innerHTML = empty("No threads for these filters yet."); return; }
      const co = (c) => `<a href="#companies/${encodeURIComponent(c.name)}">${esc(c.name.replace(/\s+(Ltd\.?|Limited)$/i, ""))}</a>${c.r6 != null || c.r3 != null ? ` <span class="m">6M</span> ${pc(c.r6)} <span class="m">3M</span> ${pc(c.r3)}` : c.chg != null ? " " + pc(c.chg) : ""}`;
      const NR = L.nifty_r || {};
      const nf = (v) => v == null ? "" : ` <span class="m">Nifty ${v > 0 ? "+" : ""}${v}%</span>`;
      $("#dbody").innerHTML = `<div class="card"><h2>${plural(rows.length, "thread")} <span class="m">tap one for its record · these play out over 2-3 quarters, so prices are the average move of its companies over the last 6 and 3 months, next to the Nifty's</span></h2>
        ${rows.slice(0, st.lim).map((e) => { const d = DIR[e.dir] || DIR.watch, d0 = DIR[e.dir0] || d;
          return `<details class="dv"><summary><div class="dv-h"><span class="dv-d">${esc(day(e.first))}</span>
            <b>${esc(e.name)}</b> <span class="${d[1]}">${d[0]}</span>
            <span class="chip">${e.on ? "on the list · " + plural(e.days_on, "day") : "off since " + esc(day(e.last_on)) + " · " + plural(e.days_on, "day") + " on it"}</span>
            <span class="dv-p" title="average move of its companies; Nifty over the same span">${e.r6 != null || e.r3 != null
              ? `<span class="dv-pr"><span class="m">6M</span> ${pc(e.r6)}${nf(NR.r6)}</span><span class="dv-pr"><span class="m">3M</span> ${pc(e.r3)}${nf(NR.r3)}</span>`
              : `${pc(e.chg)}${nf(e.nifty)}`}</span></div>
            <div class="m dv-s">${e.stage0 ? `<b>${esc(e.stage0)}</b>${e.stage && e.stage !== e.stage0 ? " → <b>" + esc(e.stage) + "</b>" : ""} · ` : ""}${esc(e.head || e.head0)}</div></summary>
            <div class="dv-b">
              ${(e.cos || []).length ? `<div><span class="m">Companies:</span> ${e.cos.map(co).join(" · ")}</div>` : ""}
              ${e.chg != null && e.days_on > 20 ? `<div><span class="m">Since it was identified (${esc(day(e.first))}):</span> ${pc(e.chg)}${nf(e.nifty)}</div>` : ""}
              <div><span class="m">When identified (${esc(day(e.first))}):</span> ${e.stage0 ? `<b>${esc(e.stage0)}</b> · ` : ""}${d0[0]} · ${esc(e.head0)}${e.move0 != null ? ` <span class="m">(price then: ${e.move0 > 0 ? "+" : ""}${e.move0}% vs Nifty over the month before)</span>` : ""}</div>
              ${e.next ? `<div><span class="m">Next trigger:</span> ${esc(e.next)}</div>` : ""}
              ${e.risk ? `<div><span class="m">What would break it:</span> ${esc(e.risk)}</div>` : ""}
              ${(e.hist || []).length > 1 ? `<div class="m" style="margin-top:6px">How the view changed</div><ul>${e.hist.map((h) => `<li>${esc(day(h.d))}: ${h.stage ? `<b>${esc(h.stage)}</b> · ` : ""}${(DIR[h.dir] || DIR.watch)[0]} · ${esc(h.head)}</li>`).join("")}</ul>` : ""}
              ${(e.since || []).length ? `<div class="m" style="margin-top:6px">Since it was identified</div><ul>${e.since.map((x) => `<li>${esc(day(x.d))} · ${esc(x.co.replace(/\s+(Ltd\.?|Limited)$/i, ""))}: ${esc(x.t)}</li>`).join("")}</ul>` : ""}
              ${(e.thread || []).length ? `<div class="m" style="margin-top:6px">The evidence it was built on</div><ul>${e.thread.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
            </div></details>`; }).join("")}
        ${rows.length > st.lim ? `<button class="kmore" id="dmore">Show all ${rows.length}</button>` : ""}</div>`;
      if ($("#dmore")) $("#dmore").onclick = () => { st.lim = 9999; draw(); };
    };
    ["#dq", "#dshow", "#ddir"].forEach((s) => $(s).addEventListener(s === "#dq" ? "input" : "change", draw));
    draw();
  }
  async function pageChains(names, T) {
    if (!window.DESK_VC) { try { await loadScript("data/valuechain.js"); } catch (e) { window.DESK_VC = {}; } }
    const V = window.DESK_VC || {};
    const themes = Object.keys(V).sort((a, b) => V[b].length - V[a].length);
    let th = store.get("vc-theme", themes[0] || ""); if (!V[th]) th = themes[0];
    let only = store.get("vc-small", false), pick = null;
    const L = { 1: ["Headline owners", "own the end product or project - where the headlines go"],
      2: ["Systems & equipment", "make what goes into it"],
      3: ["Components & materials", "parts and materials inside those systems - small share of cost, hard to replace"] };
    const size = (c) => c == null ? "" : c < 5000 ? "s" : c < 30000 ? "m" : "l";
    const SZ = { s: "small (< ₹5,000 cr)", m: "mid (₹5,000-30,000 cr)", l: "large (> ₹30,000 cr)" };
    const cap = (x) => x == null ? "size not known" : x >= 100000 ? `₹${(x / 100000).toFixed(1)} lakh cr` : `₹${fmt(Math.round(x))} cr`;
    const short = (n) => n.replace(/-\$$/, "").replace(/\s+(Ltd\.?|Limited)$/i, "");
    view.innerHTML = `<h1>Trackers</h1>
      <div class="sub">Who supplies each theme, layer by layer · read by AI from business profiles and concalls · check the company page before acting</div>
      <div class="cotabs">${Object.keys(names).map((k) => `<button data-go="#trackers/${k}" class="${k === "chains" ? "on" : ""}">${names[k]} ${k === "themes" || k === "chains" || k === "devs" || k === "rising" ? "" : `<span class="m">${(T[k] || []).length}</span>`}</button>`).join("")}</div>
      <div id="vcb"></div>`;
    if (!themes.length) { $("#vcb").innerHTML = empty("Value chains are being built - companies are read a few at a time in each update."); return; }
    const draw = () => {
      const rows = V[th].filter((r) => !only || size(r.cap) === "s");
      const by = { 1: [], 2: [], 3: [] };
      rows.forEach((r) => by[r.l].push(r));
      Object.values(by).forEach((a) => a.sort((x, y) => ((y.s || 0) - (x.s || 0)) || ((y.cap || 0) - (x.cap || 0))));
      const all = V[th];
      const nS = all.filter((r) => size(r.cap) === "s").length;
      const pill = (r, k) => `<button class="vc-p vc-${size(r.cap) || "n"} ${pick === k ? "on" : ""}" data-p="${k}" title="${esc(r.w)}">
          <span>${isWatch(r.c) ? "★ " : ""}${esc(short(r.c))}</span>${r.s != null ? `<b>${r.s}%</b>` : ""}</button>`;
      const detail = (r) => `<div class="vc-d"><div><a href="#companies/${encodeURIComponent(r.c)}"><b>${esc(r.c)}</b></a> <span class="m">· ${cap(r.cap)}${r.sector ? " · " + esc(r.sector) : ""}</span></div>
          <div>${esc(r.w)}${r.s != null ? ` · <b>${r.s}%</b> of its revenue` : ""}</div>
          <div class="m">${r.biz ? `<a href="#companies/${encodeURIComponent(r.c)}">Read its business profile →</a>` : "Business profile not written yet - open the company for its concall summary"}</div></div>`;
      $("#vcb").innerHTML = `<div class="vc-wrap">
        <div class="card vc-list"><select id="vcsel" class="vc-sel">${themes.map((t) => `<option ${t === th ? "selected" : ""}>${esc(t)} (${V[t].length})</option>`).join("")}</select>
          <div class="vc-tl">${themes.map((t) => `<button class="th-t ${t === th ? "on" : ""}" data-t="${esc(t)}"><span>${esc(t)}</span><span class="m">${V[t].length}</span></button>`).join("")}</div></div>
        <div class="card vc-main">
          <div class="vc-top"><h2>${esc(th)} <span class="m">${plural(all.length, "company")}</span></h2>
            <div class="vc-key"><span class="vc-dot vc-l"></span>large <span class="vc-dot vc-m"></span>mid <span class="vc-dot vc-s"></span>small
              <label class="vc-tog"><input type="checkbox" id="vcsm" ${only ? "checked" : ""}> small only (${nS})</label></div></div>
          ${[1, 2, 3].map((l, li) => `${li ? `<div class="vc-arrow">▼ supplies the layer above</div>` : ""}
            <div class="vc-lane vc-lane${l}"><div class="vc-lh"><b>${L[l][0]}</b> <span class="m">${by[l].length} · ${L[l][1]}</span></div>
              <div class="vc-ps">${by[l].length ? by[l].map((r, i) => pill(r, `${l}-${i}`)).join("") : `<span class="m">None found yet.</span>`}</div>
              ${pick && pick.startsWith(l + "-") && by[l][+pick.split("-")[1]] ? detail(by[l][+pick.split("-")[1]]) : ""}</div>`).join("")}
          <div class="m vc-foot">% = share of the company's revenue from this theme, where it says so. Tap a company for what it supplies.</div>
        </div></div>`;
      $("#vcb").querySelectorAll("[data-t]").forEach((b) => b.onclick = () => { th = b.dataset.t; pick = null; store.set("vc-theme", th); draw(); });
      $("#vcsel").onchange = (e) => { th = themes[e.target.selectedIndex]; pick = null; store.set("vc-theme", th); draw(); };
      $("#vcsm").onchange = (e) => { only = e.target.checked; pick = null; store.set("vc-small", only); draw(); };
      $("#vcb").querySelectorAll("[data-p]").forEach((b) => b.onclick = () => { pick = pick === b.dataset.p ? null : b.dataset.p; draw(); });
    };
    draw();
  }

  /** System status: is Market Desk updating on time, which free AIs answered or ran out, what broke. */
  /** The source scout (sources.py): which sources the Tech / Auto / Sports write-ups use; what it added or retired. */
  function sourcesCard(S) {
    if (!S || !S.tabs) return "";
    const PAGES = ["Tech", "Auto", "Sports", "Personal Finance"];
    const secs = Object.entries(S.tabs).filter(([k, t]) => !PAGES.includes(k) && (t.added || []).length);
    const tabs = Object.entries(S.tabs).filter(([k, t]) => PAGES.includes(k) && ((t.top || []).length || (t.added || []).length));
    if (!tabs.length && !secs.length) return "";
    const secHtml = secs.length ? `<h3>Sectors</h3>${secs.map(([k, t]) => `<div class="m"><b>${esc(k)}</b>: ${t.added.map((a) => `${esc(a.name)} <span title="${esc(a.why || "")}">(since ${esc(a.since)})</span>`).join(" · ")}${(t.top || []).length ? ` · most used: ${t.top.slice(0, 3).map((r) => `${esc(r[0])} <b>${r[2]}</b>/${r[1]}`).join(", ")}` : ""}</div>`).join("")}` : "";
    return `<div class="card"><h2>Sources <span class="m">Tech, Auto, Sports, Personal Finance and every sector · scored on every update by how often the write-up uses a source's stories (last 30 days) · new sources looked for weekly${S.scouted ? ", last " + esc(S.scouted) : ""}</span></h2>
      ${tabs.map(([tab, t]) => `<h3>${esc(tab)}</h3>
        <div class="m">Most used: ${(t.top || []).slice(0, 8).map((r) => `${esc(r[0])}${r[3] ? " <i>(added by the scout)</i>" : ""} <b>${r[2]}</b>/${r[1]}`).join(" · ") || "–"}</div>
        ${(t.added || []).length ? `<div class="m">On trial or added by the scout: ${t.added.map((a) => `${esc(a.name)} <span title="${esc(a.why || "")}">(since ${esc(a.since)})</span>`).join(" · ")}</div>` : ""}
        ${(t.unused || []).length ? `<div class="m">Never used by the write-up this month: ${t.unused.map(esc).join(", ")}</div>` : ""}`).join("")}
      ${secHtml}
      ${(S.events || []).length ? `<h3>What the scout did</h3>${S.events.slice().reverse().slice(0, 12).map((e) => `<div class="m">${esc(e.at)} · ${esc(e.tab)}: <b>${esc(e.act)}</b> ${esc(e.name)} - ${esc(e.why)}</div>`).join("")}` : ""}
      <div class="m">Numbers: stories the write-up used / stories that made the page. Sources the scout added are dropped again if the write-up doesn't use them for 3 weeks; your own feeds are never removed.</div></div>`;
  }
  /** The website self-check after each update (tools/site_check.py): errors, speed, file sizes. */
  function siteCard(H) {
    const x = H.site;
    if (!x) return "";
    const f = x.front || {}, pages = Object.entries(x.pages || {});
    const okN = pages.filter(([, v]) => v.ok).length;
    const hist = (H.site_hist || []).filter((r) => r[1] != null);
    return `<div class="card"><h2>Website check <span class="m">after every update, in a real browser at tablet size on a slow (3 Mbps) connection · ${esc(x.at)}</span></h2>
      <div class="tiles">
        <div class="tile"><div class="v ${f.brief_s && f.brief_s <= 6 ? "up" : "dn"}">${f.brief_s ?? "–"}s</div><div class="k">until the morning brief shows</div></div>
        <div class="tile"><div class="v">${f.wah_s ?? "–"}s</div><div class="k">until Week ahead shows</div></div>
        <div class="tile"><div class="v">${f.first_kb ?? "–"} KB</div><div class="k">downloaded before the brief shows</div></div>
        <div class="tile"><div class="v ${okN === pages.length ? "up" : "dn"}">${okN}/${pages.length}</div><div class="k">main pages open without errors</div></div>
      </div>
      ${(x.problems || []).length ? `<div class="m" style="margin-top:8px"><b>Needs attention</b> (a GitHub issue is opened if it repeats in 3 updates):</div><ul class="list">${x.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : `<div class="m" style="margin-top:8px">No problems found.</div>`}
      ${hist.length > 1 ? `<div class="m">Brief time over the last ${hist.length} updates: ${hist.map((r) => `${r[1]}s`).join(" · ")}</div>` : ""}
      <details><summary class="m" style="cursor:pointer">Biggest data files (compressed)</summary><div class="m">${(x.files || []).map(([n, kb]) => `${esc(n)} ${kb} KB`).join(" · ")}</div></details></div>`;
  }
  /** Which free AI model does which job, and what the monthly model check found (models.py). */
  function modelsCard(M) {
    if (!M || !M.roles) return "";
    const JOB = { fast: ["Quick jobs", "sorting news, checking pivots, clean-ups"], writer: ["Writing", "business sections, concall comparisons, stories, briefs"],
      storyteller: ["Joining the dots", "week, month and quarter reviews"] };
    const nm = (m) => esc(String(m || "").split("/").pop().replace(/:free$/, ""));
    const PROV = { backup: "Groq", nvidia: "NVIDIA", openrouter: "OpenRouter", mistral: "Mistral", ai: "Google", sambanova: "SambaNova" };
    const ck = M.check;
    const rows = ck ? (ck.results || []).map((r) => {
      const p = r.pivots || {}, c = r.change || {}, l = r.link || {};
      const v = r.current ? `in use (${esc((JOB[r.role] || [r.role])[0])})` : (r.switched || []).length
        ? `<b>now does: ${r.switched.map((j) => esc((JOB[j] || [j])[0])).join(", ")}</b>` : esc((p.err ? "didn't answer" : p.right < 26 ? "too many wrong pivots" : Object.values(r.verdict || {})[0] || "–").slice(0, 70));
      return `<tr><td>${nm(r.model)} <span class="m">${PROV[r.sec] || esc(r.sec)}</span></td><td>${p.err ? "–" : `${p.right}/${p.of}`}</td>
        <td>${p.secs ?? "–"}s</td><td>${c.share != null ? Math.round(c.share * 100) + "%" : "–"}</td><td>${l.secs != null && !l.err ? l.secs + "s" : "–"}</td><td>${v}</td></tr>`;
    }).join("") : "";
    return `<div class="card"><h2>AI models <span class="m">checked automatically on the 2nd of every month · a newer free model takes over a job only if it does at least as well</span></h2>
      <div class="tw"><table class="tt"><tr><th>Job</th><th>Model in use</th><th>Since</th></tr>
      ${Object.entries(M.roles).map(([r, x]) => `<tr><td><b>${esc((JOB[r] || [r])[0])}</b><div class="m">${esc((JOB[r] || ["", ""])[1])}</div></td>
        <td>${nm((x.use || [[]])[0][1])} <span class="m">${PROV[(x.use || [[]])[0][0]] || ""}</span></td><td class="m">${esc(x.since || "starting choice (29 Nov 2026 test)")}</td></tr>`).join("")}</table></div>
      <div class="m">Gemini isn't listed: Market Desk always asks Google for its latest Flash model, so it upgrades by itself.</div>
      ${(M.events || []).length ? `<h3>Changes</h3>${M.events.slice().reverse().map((e) => `<div class="m">${esc(e.at)} · ${esc((JOB[e.role] || [e.role])[0])}: ${nm(e.from)} → <b>${nm(e.to)}</b> (${esc(e.why)})</div>`).join("")}` : ""}
      ${ck ? `<h3>Last check ${esc(ck.at)} <span class="m">exam on Market Desk's own data: 31 hand-checked pivots, numbers kept true to a concall, a week's storylines</span></h3>
        <div class="tw"><table class="tt"><tr><th>Model</th><th>Pivots right</th><th>Time</th><th>Numbers true to source</th><th>Storylines</th><th>Result</th></tr>${rows}</table></div>`
        : `<div class="m">The first check runs on the 2nd of next month at 1:30 am.</div>`}</div>`;
  }

  async function pageStatus() {
    const h = await statusHtml();
    view.innerHTML = `<h1>System status</h1>
      <div class="sub">Each update records how long it took, which free AIs answered, which ran out of their daily allowance, and what broke · updated with every run</div>` + h;
  }
  async function statusHtml() {
    if (!window.DESK_HEALTH) { try { await loadScript("data/health.js"); } catch (e) { window.DESK_HEALTH = { runs: [] }; } }
    const R = (window.DESK_HEALTH || {}).runs || [];
    const now = new Date();
    const age = R.length ? (now - new Date(R[0].at.replace(" ", "T") + ":00+05:30")) / 3600000 : null;
    const days = {}; R.forEach((r) => { (days[r.at.slice(0, 10)] = days[r.at.slice(0, 10)] || []).push(r); });
    const last7 = Object.keys(days).sort().reverse().slice(0, 7);
    const quota = {}; last7.forEach((d) => days[d].forEach((r) => Object.entries(r.quota || {}).forEach(([k, t]) => {
      const q = quota[k] = quota[k] || {}; if (!q[d] || t < q[d]) q[d] = t; })));
    const warn = [];
    if (age == null) warn.push(["bad", "No update has been recorded yet - the record starts with the next update."]);
    else if (age > 6) warn.push(["bad", `The last update finished ${age.toFixed(0)} hours ago - normally there is one every 2-4 hours. Check the email from GitHub about a failed run.`]);
    last7.slice(0, 2).forEach((d) => { if (days[d].length < 5 && d < now.toISOString().slice(0, 10)) warn.push(["bad", `Only ${days[d].length} updates finished on ${d} (usually 7) - some failed or ran out of time.`]); });
    const errs = R.slice(0, 10).flatMap((r) => (r.errors || []).map((e) => `${r.at}: ${e.replace(/^!+\s*/, "")}`));
    if (errs.length) warn.push(["mid", `${plural(errs.length, "step")} failed in the last 10 updates (the rest of each update still ran).`]);
    const slow = R.slice(0, 14).filter((r) => r.min >= 65);
    if (slow.length) warn.push(["mid", `${plural(slow.length, "update")} took over 65 minutes (the limit is 75).`]);
    Object.entries(quota).forEach(([k, q]) => { const early = Object.values(q).filter((t) => t < "15:00").length;
      if (early >= 3) warn.push(["mid", `${k}'s free daily allowance ran out before 3 pm on ${early} of the last 7 days.`]); });
    if (!warn.length) warn.push(["ok", "All good: updates are on time and nothing broke recently."]);
    const sum = (o) => Object.values(o || {}).reduce((a, b) => a + b, 0);
    const prov = (o) => Object.entries(o || {}).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${esc(k.replace(/^(\w+) .*\//, "$1 "))} ${v}`).join(", ");
    return `<div class="card">${warn.map(([c, t]) => `<div class="st-w st-${c}">${c === "ok" ? "✓" : c === "bad" ? "✕" : "!"} ${esc(t)}</div>`).join("")}</div>
      ${Object.keys(quota).length ? `<div class="card"><h2>When free allowances ran out <span class="m">last 7 days · the time it first happened</span></h2>
        <div class="tw"><table class="tt"><tr><th>AI</th>${last7.map((d) => `<th>${d.slice(5)}</th>`).join("")}</tr>
        ${Object.entries(quota).map(([k, q]) => `<tr><td>${esc(k)}</td>${last7.map((d) => `<td>${q[d] || "–"}</td>`).join("")}</tr>`).join("")}</table></div></div>` : ""}
      ${siteCard(window.DESK_HEALTH || {})}
      ${sourcesCard((window.DESK_HEALTH || {}).sources)}
      ${modelsCard((window.DESK_HEALTH || {}).models)}
      ${R.length && R[0].weak !== undefined ? `<div class="card"><h2>Write-up quality <span class="m">every section is measured after it's written - stories used, bullets explained in sentences, no repeats; a weak one is redone by the full-quality writer</span></h2>
        ${(R[0].weak || []).length ? `<div class="m">Still weak after the latest update (${esc(R[0].at.slice(5))}):</div><ul class="list">${R[0].weak.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>`
          : `<div class="m">Latest update (${esc(R[0].at.slice(5))}): every section measured fine.</div>`}
        ${lessonsHtml((window.DESK_HEALTH || {}).lessons)}</div>` : ""}
      ${errs.length ? `<div class="card"><h2>What failed recently</h2>${errs.slice(0, 12).map((e) => `<div class="m st-e">${esc(e)}</div>`).join("")}</div>` : ""}
      <div class="card"><h2>Recent updates <span class="m">${R.length} recorded</span></h2><div class="tw"><table class="tt">
        <tr><th>Finished</th><th>Kind</th><th>Minutes</th><th>AI answers</th><th>AI failures</th><th>Allowances used up</th><th>Write-ups kept from before</th></tr>
        ${R.slice(0, 30).map((r) => {
          const q = Object.keys(r.quota || {});
          // before 6 Dec 2026 "used up" answers were counted as failures too: take them out of the old rows
          const old = r.at < "2026-12-06 18:00";
          const fails = Object.entries(r.fail || {}).reduce((t, [k, v]) => t + (old && q.includes(k) ? 0 : v), 0);
          return `<tr><td>${esc(r.at.slice(5))}</td><td>${esc(r.mode)}</td><td class="${r.min >= 65 ? "dn" : ""}">${r.min}</td>
          <td title="${esc(prov(r.ok))}">${sum(r.ok)}</td><td title="${esc(prov(r.fail))}" class="${fails > 10 ? "dn" : ""}">${fails}</td>
          <td title="${esc(q.map((k) => k + " at " + r.quota[k]).join(", "))}" class="m">${q.length ? q.length + " AI" + (q.length > 1 ? "s" : "") : "–"}</td><td>${r.kept || 0}</td></tr>`;
        }).join("")}</table></div>
        <div class="m">AI failures = no answer or an error (another AI then did the job). Allowances used up = an AI's free daily limit ran out - expected every day; Market Desk moves to the next AI and skips the used-up one until it resets. Hover (or long-press) a number to see which AIs.</div></div>`;
  }

  async function pageTrackers(which) {
    const D = await getTrack();
    const T = D.trackers || {};
    which = ["pivots", "themes", "chains", "devs", "rising", "results", "orders", "calls"].includes(which) ? which : "pivots";
    const names = { pivots: "Pivots", themes: "Themes", chains: "Value chains", devs: "Developments", rising: "Rising businesses", results: "Results", orders: "Order wins", calls: "Broker calls" };
    if (which === "chains") return pageChains(names, T);
    if (which === "rising") return pageRising(names);
    if (which === "devs") return pageDevs(names);
    const NOISE = /\b(drhp|ipo|public issue|sebi nod|listing on|lists on|files? (for|draft))\b/i;
    const rows0 = (T[which === "themes" ? "pivots" : which] || []).filter((r) => !/pivots|themes/.test(which) || !NOISE.test(r.what));
    const secs = [...new Set(rows0.map((r) => r.sector || "Other"))].sort();
    const st = store.get("trk-" + which, { q: "", sec: "", w: false, days: 30 });
    st.kind = "";
    view.innerHTML = `<h1>Trackers</h1>
      <div class="sub">Pulled from the news by AI and kept for four months${T.updated ? " · updated " + esc(T.updated.replace("T", " ")) : ""} · check figures in the linked story before acting</div>
      <div class="cotabs">${Object.keys(names).map((k) => `<button data-go="#trackers/${k}" class="${k === which ? "on" : ""}">${names[k]} ${k === "themes" || k === "chains" || k === "devs" || k === "rising" ? "" : `<span class="m">${(T[k] || []).length}</span>`}</button>`).join("")}</div>
      <div class="filters"><input type="search" id="kq" placeholder="Search company" value="${esc(st.q)}">
        <select id="ks"><option value="">All sectors</option>${secs.map((x) => `<option ${x === st.sec ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
        <select id="kd">${[7, 30, 90, 120].map((d) => `<option value="${d}" ${d === st.days ? "selected" : ""}>Last ${d} days</option>`).join("")}</select>
        <label class="m"><input type="checkbox" id="kw" ${st.w ? "checked" : ""}> Watchlist only</label>
        <button id="kclr" class="clr" hidden>✕ Clear filters</button></div>
      <div id="kbody"></div>`;
    const draw = () => {
      redraws.length = 0;
      Object.assign(st, { q: $("#kq").value, sec: $("#ks").value, w: $("#kw").checked, days: Number($("#kd").value) });
      store.set("trk-" + which, st);
      $("#kclr").hidden = !(st.q || st.sec || st.w || st.kind);
      const cut = new Date(); cut.setDate(cut.getDate() - st.days); const cutS = cut.toISOString().slice(0, 10);
      const allRows = rows0.filter((r) => r.date >= cutS && (!st.q || r.company.toLowerCase().includes(st.q.toLowerCase()))
        && (!st.sec || (r.sector || "Other") === st.sec) && (!st.w || isWatch(r.company)));
      const rows = allRows.filter((r) => !st.kind || (PIVOT_LBL[r.type] || "Other") === st.kind);
      const body = $("#kbody");
      const open = (c) => () => go("#companies/" + encodeURIComponent(c));
      const src = (r) => `<a class="m" href="${esc(r.link)}" target="_blank" rel="noopener" title="${esc(r.title)}">source</a>`;
      if (!rows.length) { body.innerHTML = empty("Nothing here yet for these filters."); return; }
      const full = rows; let lim = st.lim || 25;
      if (which === "themes") { $(".filters").style.display = "none"; renderThemes(body); return; }
      if (which === "pivots") {
        const byType = {}, bySec = {};
        allRows.forEach((r) => { const t = PIVOT_LBL[r.type] || "Other"; byType[t] = (byType[t] || 0) + 1; });
        rows.forEach((r) => { const k = r.sector || "Other"; bySec[k] = (bySec[k] || 0) + 1; });
        body.innerHTML = `<div class="tk-chips">${Object.entries(byType).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<button class="tk-chip ${st.kind === k ? "on" : ""}" data-k="${esc(k)}">${esc(k)} <span class="m">${v}</span></button>`).join("")}</div>
          <div class="card"><h2>${plural(rows.length, "pivot")} ${st.kind || st.sec ? `<span class="chip link" id="kfil">${esc([st.kind, st.sec].filter(Boolean).join(" · "))} ✕</span>` : `<span class="m">checked for size: small cases, routine news and opinion pieces are left out</span>`}</h2>
          <div class="pvg">${rows.slice(0, lim).map((r) => pivotLine(r)).join("")}</div>${full.length > lim ? `<button class="kmore">Show all ${full.length}</button>` : ""}</div>
          <details class="card tk-ch"><summary><h2>Pivots by sector <span class="m">chart · tap a bar to filter</span></h2></summary><div id="kp2"></div></details>`;
        body.querySelectorAll(".tk-chip").forEach((b) => b.onclick = () => { st.kind = st.kind === b.dataset.k ? "" : b.dataset.k; draw(); });
        if ($("#kfil")) $("#kfil").onclick = () => { st.kind = ""; $("#ks").value = ""; draw(); };
        barChart($("#kp2"), Object.entries(bySec).sort((a, b) => b[1] - a[1]).slice(0, 12).map(([k, v]) => ({ label: k, value: v, onclick: () => { $("#ks").value = k; draw(); } })), "pivot");
      } else if (which === "results") {
        const both = rows.filter((r) => r.rev_yoy != null && r.pat_yoy != null);
        const clamp = (v) => Math.max(-100, Math.min(300, v));
        const RC = { strong: "--pos", weak: "--neg", mixed: "--s4", "in-line": "--neu" };
        const bySec = {};
        rows.filter((r) => r.pat_yoy != null).forEach((r) => { (bySec[r.sector || "Other"] = bySec[r.sector || "Other"] || []).push(r.pat_yoy); });
        const secRows = Object.entries(bySec).filter(([, v]) => v.length >= 2).map(([k, v]) => ({ k, m: median(v), n: v.length })).sort((a, b) => b.m - a.m);
        body.innerHTML = `<div class="card"><h2>${plural(rows.length, "result")}</h2><div class="tw"><table class="tt"><tr><th>Company</th><th>Qtr</th><th>Revenue Rs cr</th><th>YoY</th><th>Net profit Rs cr</th><th>YoY</th><th>Read</th><th>Date</th></tr>
            ${rows.slice(0, lim).map((r) => `<tr><td>${isWatch(r.company) ? "★ " : ""}<a href="#companies/${encodeURIComponent(r.company)}">${esc(r.company)}</a><div class="m">${esc(r.sector || "")}</div></td>
              <td>${esc(r.quarter)}</td><td>${r.revenue == null ? "–" : fmtM(r.revenue)}</td><td class="${pctCls(r.rev_yoy)}">${pct(r.rev_yoy)}</td>
              <td>${r.profit == null ? "–" : fmtM(r.profit)}</td><td class="${pctCls(r.pat_yoy)}">${pct(r.pat_yoy)}</td>
              <td>${r.read ? `<span class="rd ${esc(r.read.replace(/\W/g, ""))}">${esc(r.read)}</span>` : ""}</td><td>${esc(r.date.slice(5))} ${src(r)}</td></tr>`).join("")}</table>${full.length > lim ? `<button class="kmore">Show all ${full.length}</button>` : ""}</div></div>
          ${both.length >= 3 ? `<details class="card tk-ch"><summary><h2>Sales growth vs profit growth <span class="m">YoY %, one dot per company · dashed lines = medians</span></h2></summary>
            ${legend([["Strong", cssv("--pos")], ["Weak", cssv("--neg")], ["Mixed", cssv("--s4")], ["In line / not stated", cssv("--neu")]])}<div id="kr1"></div>
            <div class="help">Top-right of the dashed lines: sales and profit both growing faster than the typical company. High sales growth with low profit growth points to margin pressure. Values beyond -100% / +300% are drawn at the edge. Tap a dot to open the company.</div></details>` : ""}
          ${secRows.length ? `<details class="card tk-ch"><summary><h2>Median profit growth by sector <span class="m">YoY %, sectors with 2+ results</span></h2></summary><div id="kr2"></div></details>` : ""}`;
        if (both.length >= 3) scatterChart($("#kr1"), both.map((r) => ({ label: r.company + (r.quarter ? " · " + r.quarter : ""), x: clamp(r.rev_yoy), y: clamp(r.pat_yoy),
          color: cssv(RC[r.read] || "--neu"), note: r.read ? "Read: " + esc(r.read) : "", onclick: open(r.company) })), "Revenue growth YoY %", "Profit growth YoY %");
        if (secRows.length) rankChart($("#kr2"), secRows.map((x) => ({ label: x.k, value: Math.round(x.m * 10) / 10, color: cssv(x.m >= 0 ? "--pos" : "--neg"),
          note: plural(x.n, "company"), onclick: () => { $("#ks").value = x.k; draw(); } })), "% median profit growth");
      } else if (which === "orders") {
        const val = rows.filter((r) => r.value != null).sort((a, b) => b.value - a.value);
        const bySec = {};
        val.forEach((r) => { const k = r.sector || "Other"; bySec[k] = (bySec[k] || 0) + r.value; });
        body.innerHTML = `<div class="card"><h2>${plural(rows.length, "order")}</h2><div class="tw"><table class="tt"><tr><th>Company</th><th>Rs cr</th><th>Client</th><th>For</th><th>Date</th></tr>
          ${rows.slice(0, lim).map((r) => `<tr><td>${isWatch(r.company) ? "★ " : ""}<a href="#companies/${encodeURIComponent(r.company)}">${esc(r.company)}</a><div class="m">${esc(r.sector || "")}</div></td>
            <td>${r.value == null ? "–" : fmtM(r.value)}</td><td>${esc(r.client)}</td><td>${esc(r.what)}</td><td>${esc(r.date.slice(5))} ${src(r)}</td></tr>`).join("")}</table>${full.length > lim ? `<button class="kmore">Show all ${full.length}</button>` : ""}</div></div>
          ${val.length ? `<details class="card tk-ch"><summary><h2>Biggest orders <span class="m">Rs crore</span></h2></summary><div id="ko1"></div></details>
          <details class="card tk-ch"><summary><h2>Order value by sector <span class="m">Rs crore, total in the period</span></h2></summary><div id="ko2"></div></details>` : ""}`;
        if (val.length) {
          barChart($("#ko1"), val.slice(0, 15).map((r) => ({ label: r.company, value: Math.round(r.value), note: esc([r.client, r.what].filter(Boolean).join(" · ")), onclick: open(r.company) })), "Rs crore");
          barChart($("#ko2"), Object.entries(bySec).sort((a, b) => b[1] - a[1]).slice(0, 15).map(([k, v]) => ({ label: k, value: Math.round(v), onclick: () => { $("#ks").value = k; draw(); } })), "Rs crore");
        }
      } else {
        const posA = (r) => /upgrade|initiate|raise/.test(r.action) && !/sell|reduce|underweight/i.test(r.rating) || (/buy|add|outperform|overweight/i.test(r.rating) && !/downgrade|cut/.test(r.action));
        const negA = (r) => /downgrade|cut/.test(r.action) || /sell|reduce|underperform|underweight/i.test(r.rating);
        const KINDS = [["research", "Brokerage research"], ["technical", "Trading picks & technical calls"], ["quant", "Automated stock scores"]];
        const kindOf = (r) => r.kind || "research";
        const nK = {}; rows.forEach((r) => { nK[kindOf(r)] = (nK[kindOf(r)] || 0) + 1; });
        let ck = store.get("trk-callkind", "research"); if (!nK[ck]) ck = "research";
        const rk = rows.filter((r) => kindOf(r) === ck);
        const bySec = {};
        rk.forEach((r) => { const k = r.sector || "Other"; const o = bySec[k] = bySec[k] || { pos: 0, neg: 0, neu: 0 }; if (negA(r)) o.neg++; else if (posA(r)) o.pos++; else o.neu++; });
        const cnt = {};
        rk.forEach((r) => { cnt[r.company] = (cnt[r.company] || 0) + 1; });
        const icAll = ((window.DESK_TRACK || {}).ic || []).filter((r) => !$("#ks").value || r.sector === $("#ks").value)
          .slice().sort((a, b) => (b.init - a.init) || (a.date < b.date ? 1 : -1));
        const HELP = { research: "rating and target price from a brokerage's research desk",
          technical: "short-term trading ideas from TV / web analysts - with stop-losses, usually days to weeks",
          quant: "scores from rating websites' formulas - no analyst behind them" };
        body.innerHTML = `<div class="tk-chips">${KINDS.filter(([k]) => nK[k]).map(([k, n]) => `<button class="tk-chip ${k === ck ? "on" : ""}" data-ck="${k}">${n} <span class="m">${nK[k]}</span></button>`).join("")}</div>
          <div class="card"><h2>${plural(rk.length, "call")} <span class="m">${HELP[ck]}</span></h2><div class="tw"><table class="tt"><tr><th>Company</th><th>${ck === "technical" ? "From" : "Broker"}</th><th>Rating</th><th>Target Rs</th><th>Action</th><th>Date</th></tr>
          ${rk.slice(0, lim).map((r) => `<tr><td>${isWatch(r.company) ? "★ " : ""}<a href="#companies/${encodeURIComponent(r.company)}">${esc(r.company)}</a><div class="m">${esc(r.sector || "")}</div></td>
            <td>${esc(r.broker)}</td><td class="${negA(r) ? "dn" : posA(r) ? "up" : ""}">${esc(r.rating)}</td><td>${r.target == null ? "–" : fmt(Math.round(r.target))}</td>
            <td>${esc(r.action === "initiate" ? "starts coverage" : r.action)}${r.why ? `<div class="m">${esc(r.why)}</div>` : ""}</td><td>${esc(r.date.slice(5))} ${src(r)}</td></tr>`).join("")}</table>${rk.length > lim ? `<button class="kmore">Show all ${rk.length}</button>` : ""}</div></div>
          ${ck === "research" && icAll.length ? `<details class="card tk-ch"><summary><h2>Broker research notes <span class="m">starts of coverage first, then notes · read from the articles · ${icAll.length}</span></h2></summary>${icAll.slice(0, st.lim > 25 ? 1000 : 10).map((r) => icNote(r, true)).join("")}</details>` : ""}
          <details class="card tk-ch"><summary><h2>Brokers' tilt by sector <span class="m">chart · bullish → · ← bearish</span></h2></summary><div id="kc1"></div></details>
          <details class="card tk-ch"><summary><h2>Most-discussed stocks <span class="m">chart · number of calls</span></h2></summary><div id="kc2"></div></details>`;
        body.querySelectorAll("[data-ck]").forEach((b) => b.onclick = () => { store.set("trk-callkind", b.dataset.ck); draw(); });
        divergingChart($("#kc1"), Object.entries(bySec).sort((a, b) => (b[1].pos + b[1].neg) - (a[1].pos + a[1].neg)).slice(0, 15).map(([k, o]) => ({
          label: k, pos: o.pos, neg: o.neg, neu: o.neu, total: o.pos + o.neg + o.neu,
          tip: `<b>${esc(k)}</b><br>${o.pos} bullish · ${o.neg} bearish · ${o.neu} neutral<br><span class="m">Tap to filter</span>`,
          onclick: () => { $("#ks").value = k; draw(); } })));
        barChart($("#kc2"), Object.entries(cnt).sort((a, b) => b[1] - a[1]).slice(0, 12).map(([k, v]) => ({ label: k, value: v,
          note: esc(rk.filter((r) => r.company === k).map((r) => r.broker + ": " + r.rating).slice(0, 5).join("<br>")), onclick: open(k) })), "call");
      }
    };
    ["kq", "ks", "kw", "kd"].forEach((id) => { $("#" + id).addEventListener(id === "kq" ? "input" : "change", () => { st.lim = 25; draw(); }); });
    $("#kclr").onclick = () => { $("#kq").value = ""; $("#ks").value = ""; $("#kw").checked = false; st.kind = ""; st.lim = 25; draw(); };
    $("#kbody").addEventListener("click", (e) => { if (e.target.closest(".kmore")) { st.lim = 100000; draw(); } });
    $("#kbody").addEventListener("toggle", (e) => { if (e.target.open) redraws.forEach((f) => f()); }, true);
    draw();
  }

  async function pagePresentations() {
    const all = await getPres();
    await loadCtx();
    const hasCall = (d) => (window.DESK_CONCALLS.calls || []).some((c) => c.code === d.code);
    if (!all.length) { view.innerHTML = empty("No investor presentations collected yet - they're picked up from BSE on every update."); return; }
    const wl = watchlist();
    const isW = (d) => wl.some((w) => sameCo(d.company, w) || d.company.toLowerCase().includes(w.toLowerCase()));
    const secs = [...new Set(all.map((d) => d.sector || "Unsorted"))].sort();
    const days = [...new Set(all.map((d) => d.when.slice(0, 10)))];
    const perDay = days.slice(0, 14).reverse().map((d) => ({ label: d.slice(5), value: all.filter((x) => x.when.startsWith(d)).length }));
    view.innerHTML = `<div class="sub"><a href="#concalls">← Concalls</a></div><h1>Investor presentations</h1>
      <div class="sub">Filed by companies on BSE · ${plural(all.length, "deck")} over the last ${plural(days.length, "day")} · newest first${wl.length ? " · ★ = your watchlist" : ""}</div>
      <div class="card"><h2>Decks filed per day</h2><div id="pd"></div></div>
      <div class="card"><div class="filters"><input type="search" id="pq" placeholder="Search company or title">
        <select id="ps"><option value="">All sectors</option>${secs.map((x) => `<option>${esc(x)}</option>`).join("")}</select>
        <label class="m"><input type="checkbox" id="pw"> Watchlist only</label><button id="pclr" class="clr" hidden>✕ Clear filters</button></div>
        <ul class="list" id="pl"></ul></div>`;
    const box = $("#pd");
    const W = Math.max(280, box.clientWidth || 600), H = 120, bw = W / perDay.length;
    const mx = Math.max(1, ...perDay.map((r) => r.value));
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H + 18}" width="100%" role="img" aria-label="Decks per day">${perDay.map((r, i) => {
      const h = (r.value / mx) * H;
      return `<rect x="${i * bw + 3}" y="${H - h}" width="${bw - 6}" height="${h}" rx="3" fill="var(--s1)"><title>${r.label}: ${r.value}</title></rect>
        <text x="${i * bw + bw / 2}" y="${H + 14}" text-anchor="middle" class="lab" style="font-size:10px">${r.label}</text>`;
    }).join("")}</svg>`;
    const draw = () => {
      const q = $("#pq").value.toLowerCase(), sec = $("#ps").value, wo = $("#pw").checked;
      $("#pclr").hidden = !(q || sec || wo);
      const rows = all.filter((d) => (!q || (d.company + " " + d.title).toLowerCase().includes(q))
        && (!sec || (d.sector || "Unsorted") === sec) && (!wo || isW(d)))
        .sort((a, b) => (isW(b) - isW(a)) || (a.when < b.when ? 1 : -1));
      $("#pl").innerHTML = rows.slice(0, shownP).map((d) => `<li>
        <div class="t">${isW(d) ? "★ " : ""}<a href="#companies/${encodeURIComponent(d.company)}">${esc(d.company)}</a> ·
          <a href="${esc(d.pdf)}" target="_blank" rel="noopener">open deck (PDF)</a>${hasCall(d) ? ` · <a href="#companies/${encodeURIComponent(d.company)}">concall summary</a>` : ""}</div>
        <div class="src">${esc(d.sector || "Unsorted")} · ${when(d.when)}${d.title ? " · " + esc(d.title.slice(0, 140)) : ""}</div>
        ${d.one ? `<div class="cp" style="font-size:13.5px;margin-top:2px">${esc(d.one)}</div>` : ""}</li>`).join("")
        + (rows.length > shownP ? `<li><button id="pmore">Show ${Math.min(100, rows.length - shownP)} more</button></li>` : "")
        || `<li class="m">Nothing matches.</li>`;
      const pm = $("#pmore"); if (pm) pm.onclick = () => { shownP += 100; draw(); };
    };
    let shownP = 50;
    $("#pclr").onclick = () => { $("#pq").value = ""; $("#ps").value = ""; $("#pw").checked = false; shownP = 50; draw(); };
    $("#pq").oninput = () => { shownP = 50; draw(); }; $("#ps").onchange = () => { shownP = 50; draw(); }; $("#pw").onchange = () => { shownP = 50; draw(); }; draw();
  }

  async function pageArchive() {
    if (!IDX.briefs.length) { view.innerHTML = empty("No briefs yet."); return; }
    if (!window.DESK_NEWSARCH) { try { await loadScript("data/newsarchive.js"); } catch (e) { window.DESK_NEWSARCH = []; } }
    const have = new Set(IDX.briefs.map((b) => b.date));
    const older = window.DESK_NEWSARCH.filter((a) => !have.has(a.date)).reverse();
    view.innerHTML = `<h1>Archive</h1><div class="sub">Full briefs for about three months; after that each day's big picture and top headlines are kept for good</div>
      <div class="card archive">${IDX.briefs.slice().reverse().map((b) => {
        const top = Object.entries(b.cats).sort((x, y) => y[1] - x[1]).slice(0, 3).map((x) => x[0]).join(", ");
        return `<a href="#today/${b.date}"><span><b>${esc(b.label)}</b><br><span class="m">${esc(top)}</span></span>
          <span class="m" style="text-align:right">${plural(b.stats.relevant, "story")}<br>${fmt(b.stats.articles)} articles</span></a>`;
      }).join("")}</div>
      ${older.length ? `<h2 style="margin:18px 0 8px">Older briefs</h2><div class="card">${older.map((a) => `<details class="sum"><summary><span class="n">${esc(a.label)}</span>
        <span class="m">${esc((a.top || [])[0] || "")}</span></summary><div class="b md">${a.big}
        ${(a.top || []).length ? `<h3>Top headlines</h3><ul>${a.top.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}</div></details>`).join("")}</div>` : ""}`;
  }

  /* ------------------------------------------------------------ watchlist: everything new on your companies */
  async function pageWatchlist() {
    view.innerHTML = `<div class="loading">Loading…</div>`;
    await Promise.all([getConcalls(), getPres(), getTrack(), getDir(),
      window.DESK_CONEWS ? 0 : loadScript("data/conews.js").catch(() => { window.DESK_CONEWS = {}; })]);
    const wl = watchlist();
    const lastSeen = store.get("wl-seen", ""), now = new Date().toISOString().slice(0, 10);
    const dirNames = (window.DESK_DIR || []).map((d) => d.n || d.name || d[1] || "").filter(Boolean);
    const T = (window.DESK_TRACK || {}).trackers || {}, IC = (window.DESK_TRACK || {}).ic || [];
    const cc = window.DESK_CONCALLS || { calls: [] }, P = window.DESK_PRES || [];
    const cut = new Date(Date.now() - 90 * 864e5).toISOString().slice(0, 10);
    const match = (n, w) => n && (sameCo(n, w) || String(n).toLowerCase().includes(w.toLowerCase()));
    const cards = wl.map((w) => {
      const ev = [];
      Object.entries(window.DESK_CONEWS).filter(([n]) => match(n, w)).forEach(([, list]) => list.forEach((m) =>
        ev.push({ d: m.d, k: "News", h: `<span class="t" data-sid="${m.id}" data-story-date="${m.d}">${esc(m.t)}</span> ${sentChip(m.s)}` })));
      cc.calls.filter((c) => match(c.company, w)).forEach((c) => ev.push({ d: c.date, k: "Concall",
        h: `<a href="#companies/${encodeURIComponent(c.company)}">${esc(c.quarter)} concall summary</a>${c.tone ? ` <span class="tone ${esc(c.tone)}">${esc(c.tone)}</span>` : ""}` }));
      (T.results || []).filter((r) => match(r.company, w)).forEach((r) => ev.push({ d: r.date, k: "Results",
        h: `${esc(r.quarter || "")}: revenue <span class="${pctCls(r.rev_yoy)}">${pct(r.rev_yoy)}</span>, profit <span class="${pctCls(r.pat_yoy)}">${pct(r.pat_yoy)}</span>${r.read ? " · " + esc(r.read) : ""} <a class="m" href="${esc(r.link)}" target="_blank" rel="noopener">source</a>` }));
      (T.orders || []).filter((r) => match(r.company, w)).forEach((r) => ev.push({ d: r.date, k: "Order",
        h: `${r.value == null ? "" : "Rs " + fmtM(r.value) + " cr "}${esc(r.client ? "from " + r.client : "")} ${esc(r.what || "")} <a class="m" href="${esc(r.link)}" target="_blank" rel="noopener">source</a>` }));
      (T.calls || []).filter((r) => match(r.company, w)).forEach((r) => ev.push({ d: r.date, k: "Broker",
        h: `${esc(r.broker)}: ${esc(r.rating || "")}${r.target ? ", target Rs " + fmt(Math.round(r.target)) : ""}${r.action ? " (" + esc(r.action) + ")" : ""}${r.why ? ` <span class="m">- ${esc(r.why)}</span>` : ""}` }));
      IC.filter((r) => match(r.company, w)).forEach((r) => ev.push({ d: r.date, k: r.init ? "Initiation" : "Research", h: icNote(r, false) }));
      (T.pivots || []).filter((r) => match(r.company, w)).forEach((r) => ev.push({ d: r.date, k: "Pivot", h: pivotLine(r, false) }));
      RA().filter((r) => r.matches.some((m) => match(m.company, w))).forEach((r) => ev.push({ d: r.date, k: "Read-across",
        h: `${raDir(r)} ${esc(r.src)}: ${esc(r.trend)}` }));
      P.filter((d) => match(d.company, w)).forEach((d) => ev.push({ d: d.date, k: "Deck",
        h: `<a href="${esc(fixLink(d.pdf))}" target="_blank" rel="noopener">${esc(d.title || "Investor presentation")}</a>${d.one ? ` <span class="m">- ${esc(d.one)}</span>` : ""}` }));
      const seen = new Set(), sig = (e) => e.k + "|" + e.h.replace(/<[^>]+>/g, "").replace(/\W+/g, "").toLowerCase().slice(0, 90);
      // newest first, and the same story carried in two days' briefs only once
      const list = ev.filter((e) => e.d && e.d >= cut).sort((a, b) => (a.d < b.d ? 1 : -1)).filter((e) => !seen.has(sig(e)) && seen.add(sig(e)));
      const fresh = list.filter((e) => lastSeen && e.d > lastSeen).length;
      let name = (cc.calls.find((c) => match(c.company, w)) || {}).company || dirNames.find((n) => match(n, w)) || w;
      if (name === name.toUpperCase()) name = name.toLowerCase().replace(/\b\w/g, (ch) => ch.toUpperCase());
      return { w, name, list, fresh, last: list.length ? list[0].d : "" };
    }).sort((a, b) => (a.last < b.last ? 1 : -1));
    view.innerHTML = `${deskBar("watchlist")}<h1>★ Watchlist</h1><div class="sub">Everything on your companies from the last 90 days - news, concalls, results, orders, broker calls and research, pivots, decks · saved in this browser${lastSeen ? ` · "new" = since your last visit (${esc(lastSeen)})` : ""}</div>
      <div class="card"><div class="filters"><input id="wadd" list="wdl" placeholder="Add a company - type a few letters" style="flex:1;min-width:220px"><datalist id="wdl"></datalist>
        <button class="primary" id="waddb">Add</button></div>
        <div class="chips" style="margin-top:8px">${wl.map((w) => `<span class="chip">${esc(w)} <a href="javascript:void 0" data-rm="${esc(w)}" title="Remove" style="text-decoration:none">✕</a></span>`).join("") || `<span class="m">Nothing yet - add companies above, or tap ☆ Watch on any company page.</span>`}</div></div>
      ${cards.map((c) => `<div class="card"><h2><a href="#companies/${encodeURIComponent(c.name)}">${esc(c.name)}</a> <span class="m">${plural(c.list.length, "update")}${c.fresh ? ` · <b class="up">${c.fresh} new</b>` : ""}</span></h2>
        ${c.list.length ? `<ul class="list wl">${c.list.slice(0, 12).map((e) => `<li><span class="chip">${esc(e.k)}</span>${lastSeen && e.d > lastSeen ? ` <span class="chip ini">new</span>` : ""} <span class="m">${esc(e.d.slice(5))}</span> ${e.h}</li>`).join("")}</ul>
          ${c.list.length > 12 ? `<div class="m"><a href="#companies/${encodeURIComponent(c.name)}">All ${c.list.length} on the company page →</a></div>` : ""}` : `<div class="m">Nothing in the last 90 days.</div>`}</div>`).join("")}`;
    const dl = $("#wdl"), inp = $("#wadd");
    inp.oninput = () => { const q = inp.value.toLowerCase(); dl.innerHTML = q.length < 2 ? "" : dirNames.filter((n) => n.toLowerCase().includes(q)).slice(0, 20).map((n) => `<option value="${esc(n)}">`).join(""); };
    const add = () => { const v = inp.value.trim(); if (!v) return; if (!watchlist().some((w) => w.toLowerCase() === v.toLowerCase())) store.set("watchlist", watchlist().concat([v])); route(); };
    $("#waddb").onclick = add; inp.onkeydown = (e) => { if (e.key === "Enter") add(); };
    view.querySelectorAll("[data-rm]").forEach((a) => { a.onclick = () => { store.set("watchlist", watchlist().filter((w) => w !== a.dataset.rm)); route(); }; });
    view.querySelectorAll("[data-sid]").forEach((d) => d.addEventListener("click", async () => {
      currentBrief = await getBrief(d.dataset.storyDate); current = currentBrief.date; openStory(d.dataset.sid);
    }));
    store.set("wl-seen", now);
  }

  function pageSettings() {
    view.innerHTML = `<h1>Settings</h1><div class="sub">Saved in this browser only - your watchlist is never published.</div>
      <div class="card"><h2>Watchlist</h2><p class="help">Easiest: tap <b>☆ Watch</b> on any company page, or use <a href="#watchlist">★ My desk → Watchlist</a>. Companies here are pulled to the top of every brief. Separate with commas; part of a name is enough.</p>
        <input type="text" id="wl" style="width:100%" placeholder="e.g. Trident, Apollo Hospitals, KPR Mill" value="${esc(watchlist().join(", "))}">
        <div style="margin-top:10px"><button class="primary" id="wls">Save</button> <span class="m" id="wlm"></span></div></div>
      <div class="card"><h2>Appearance</h2><select id="th"><option value="auto">Match my device</option><option value="light">Light</option><option value="dark">Dark</option></select>
        <select id="lk" style="margin-left:8px"><option value="modern">Modern look</option><option value="classic">Classic look</option></select></div>
      <div class="card"><h2>Today page: show in full</h2><p class="help">Ticked sections always open in full; unticked ones show the first part with "Show all". Tapping "Show all" or "Show less" on the page changes this too.</p>
        ${[["explained", "Top stories, explained"]]
          .map(([k, l]) => `<label style="display:block;margin:6px 0"><input type="checkbox" data-open="${k}" ${store.get("open-" + k, false) ? "checked" : ""}> ${l}</label>`).join("")}</div>
      <div class="card"><h2>Swiping between tabs</h2><p class="help">On a tablet or phone, swipe sideways anywhere on the page to move to the next or previous tab.</p>
        <select id="swd"><option value="right-next">Swipe right → next tab, swipe left → previous</option><option value="left-next">Swipe left → next tab, swipe right → previous</option></select></div>
      <div class="card help"><h2>About</h2>
        <p>The site is rebuilt automatically every morning: news from your RSS feeds (last 24 hours), and summaries of new concall transcripts filed on BSE.</p>
        <p>Last update: <b>${esc((IDX.updated || "").replace("T", " "))}</b> · ${plural(IDX.briefs.length, "brief")} · ${plural(IDX.concalls || 0, "concall summary")}.</p>
        <p>On a tablet or phone, use your browser's menu → <b>Add to Home screen</b> to open it like an app.</p>
        <p>Summaries are written by AI from headlines and transcripts. Check important figures against the linked sources.</p></div>
      <h2 class="sect" id="system" style="margin-top:28px">System status <span class="m">updates, free AI allowances, AI models, website check - for when something looks wrong</span></h2>
      <div id="sysbox"><div class="m">Loading…</div></div>`;
    statusHtml().then((h) => { const b = view.querySelector("#sysbox"); if (b) b.innerHTML = h; }).catch(() => {});
    $("#wls").onclick = () => {
      const v = $("#wl").value.split(",").map((x) => x.trim()).filter(Boolean);
      store.set("watchlist", v); $("#wlm").textContent = "Saved.";
    };
    view.querySelectorAll("[data-open]").forEach((c) => { c.onchange = () => store.set("open-" + c.dataset.open, c.checked); });
    $("#swd").value = store.get("swipe", "right-next");
    $("#swd").onchange = (e) => store.set("swipe", e.target.value);
    $("#th").value = store.get("theme", "auto");
    $("#lk").value = store.get("look", "modern");
    $("#lk").onchange = (e) => setLook(e.target.value);
    $("#th").onchange = (e) => {
      store.set("theme", e.target.value);
      if (e.target.value === "auto") delete document.documentElement.dataset.theme;
      else document.documentElement.dataset.theme = e.target.value;
    };
  }

  /* ------------------------------------------------------------ router */
  // One page load at a time: a tap while a page is still loading is remembered and done next (the newest wins), so
  // a slow load can never finish on top of the page you moved to.
  let routing = null, routeAgain = false;
  function route() {
    if (routing) { routeAgain = true; markTab(); return routing; }
    routing = (async () => {
      try { do { routeAgain = false; await routeOnce(); } while (routeAgain); } finally { routing = null; }
    })();
    return routing;
  }
  function markTab() {
    const h = decodeURIComponent(location.hash.slice(1)) || "today";
    const [tab, ...rest] = h.split("/");
    const key = tab === "tab" ? "tab-" + rest.join("/") : tab === "presentations" ? "concalls" : ["watchlist", "search", "notes"].includes(tab) ? "mydesk" : tab === "status" ? "settings" : tab;
    document.querySelectorAll("#tabs a").forEach((a) => a.classList.toggle("on", a.dataset.tab === key));
  }
  async function routeOnce() {
    hideTip(); pop.hidden = true; redraws.length = 0;
    const h = decodeURIComponent(location.hash.slice(1)) || "today";
    const [tab, ...rest] = h.split("/");
    const arg = rest.join("/");
    const key = tab === "tab" ? "tab-" + arg : tab === "presentations" ? "concalls" : ["watchlist", "search", "notes"].includes(tab) ? "mydesk" : tab === "status" ? "settings" : tab;
    if (["watchlist", "search", "notes"].includes(tab)) store.set("mydesk", tab);
    document.querySelectorAll("#tabs a").forEach((a) => a.classList.toggle("on", a.dataset.tab === key));

    const on = document.querySelector("#tabs a.on");
    if (on) on.scrollIntoView({ block: "nearest", inline: "center" });
    try {
      if (tab === "today") await pageToday(arg || null);
      else if (tab === "sectors") await pageSectors(arg || null);
      else if (tab === "companies") await pageCompanies(arg || null);
      else if (tab === "concalls") await pageConcalls(arg || null);
      else if (tab === "peers") await pagePeers(arg || null);
      else if (tab === "presentations") await pagePresentations();
      else if (tab === "markets") await pageMarkets();
      else if (tab === "trackers") await pageTrackers(arg || null);
      else if (tab === "tab") await pageTab(arg);
      else if (tab === "archive") await pageArchive();
      else if (tab === "reads") await pageReads(arg || null);
      else if (tab === "notes") pageNotes();
      else if (tab === "search") await pageSearch(arg ? decodeURIComponent(arg) : "");
      else if (tab === "settings") pageSettings();
      else if (tab === "status") await pageStatus();
      else if (tab === "watchlist") await pageWatchlist();
      else if (tab === "mydesk") { location.replace("#" + store.get("mydesk", "watchlist")); return; }
      else await pageToday(null);
    } catch (e) {
      if (routeAgain) return;  // you've already moved on: that page is drawn next, no error to show
      console.error(e);
      view.innerHTML = empty("Something went wrong loading this page: " + esc(e.message)
        + ` <button class="btn" onclick="location.href=location.pathname+'?r='+Date.now()+location.hash">Reload fresh</button>`);
    }
    if (routeAgain) return;
    fillDecks(view);
    numberRefs(view);
    tidyText(view);
    if (!arg) scrollTo(0, 0);
    // after the first page is on screen, fetch the shared company data quietly so the next page opens at once
    if (!route.warm) { route.warm = 1; const warm = () => { loadCtx(); readsData(); if (!window.DESK_CONEWS) loadScript("data/conews.js").catch(() => {}); }; if (window.requestIdleCallback) requestIdleCallback(warm, { timeout: 2500 }); else setTimeout(warm, 1200); }
  }
  // extra tabs (e.g. Tech, Auto) from the latest edition, placed before Archive
  // every page in the top bar (it wraps onto a second line when the screen is narrow); Settings is the gear at the end
  const arch = document.querySelector('#tabs a[data-tab="archive"]');
  (IDX.tabs || []).forEach((n) => {
    const a = document.createElement("a");
    a.href = "#tab/" + encodeURIComponent(n); a.dataset.tab = "tab-" + n; a.textContent = n;
    arch.parentNode.insertBefore(a, arch);
  });
  addEventListener("hashchange", route);

  /* ------------------------------------------------------------ swipe between tabs (tablet / phone) */
  const navTabs = () => [...document.querySelectorAll("#tabs a")].filter((a) => a.dataset.tab !== "settings");
  const scrollsSideways = (el) => {
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      if (n.scrollWidth > n.clientWidth + 4) {
        const ox = getComputedStyle(n).overflowX;
        if (ox === "auto" || ox === "scroll") return true;
      }
    }
    return false;
  };
  let sw = null;
  addEventListener("touchstart", (e) => {
    if (e.touches.length !== 1 || !pop.hidden) { sw = null; return; }
    const t = e.target;
    if (t.closest("input, select, textarea, svg, #tabs") || scrollsSideways(t)) { sw = null; return; }
    sw = { x: e.touches[0].clientX, y: e.touches[0].clientY, at: Date.now() };
  }, { passive: true });
  addEventListener("touchend", (e) => {
    if (!sw) return;
    const dx = e.changedTouches[0].clientX - sw.x, dy = e.changedTouches[0].clientY - sw.y, ms = Date.now() - sw.at;
    sw = null;
    if (Math.abs(dx) < 80 || Math.abs(dy) > Math.abs(dx) * 0.6 || ms > 800) return;
    const tabs = navTabs(), i = tabs.findIndex((a) => a.classList.contains("on"));
    if (i < 0) return;
    // default: finger moving right -> next tab (can be flipped in Settings)
    const forward = store.get("swipe", "right-next") === "right-next" ? dx > 0 : dx < 0;
    const j = i + (forward ? 1 : -1);
    if (j < 0 || j >= tabs.length) return;
    view.classList.remove("slide-l", "slide-r"); void view.offsetWidth;
    view.classList.add(forward ? "slide-l" : "slide-r");
    location.hash = tabs[j].getAttribute("href");
  }, { passive: true });

  route();
})();
