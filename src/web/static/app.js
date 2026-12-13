"use strict";
// All text from the files is inserted with textContent, never as HTML, so supplier text
// cannot run as code in the page.

const TOKEN = document.querySelector('meta[name="app-token"]').content;
const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) if (c != null) node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return node;
}

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Token": TOKEN }, body: JSON.stringify(body),
  };
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (_) { /* empty */ }
  if (!res.ok) throw new Error(data.error || `The app answered with error ${res.status}.`);
  return data;
}

function showMessage(text, kind = "info") {
  const m = $("message");
  m.hidden = !text;
  m.className = `banner ${kind === "error" ? "bad" : "info"}`;
  m.textContent = text || "";
}

const money = (s) => (s == null ? "–" : Number(s).toLocaleString("en-MY", { minimumFractionDigits: 4, maximumFractionDigits: 4 }));
const signed = (s) => (s == null ? "–" : (Number(s) > 0 ? "+" : "") + money(s));
const pct = (s) => (s == null ? "–" : (Number(s) > 0 ? "+" : "") + Number(s).toFixed(1) + "%");
const day = (s) => new Date(`${s}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const first = (s) => (s ? s[0].toUpperCase() + s.slice(1) : "");
// SAP writes names in capitals. Keep capitals only for codes and units such as NTC or 2000W.
const itemName = (s) => first(s.split(" ").map((w) => (/\d/.test(w) || !/[AEIOUY]/i.test(w) ? w : w.toLowerCase())).join(" ")).replace(/(\d)MM\b/g, "$1mm");
const src = (s) => (s ? `${s.file}, ${s.sheet || "-"}, row ${s.row}` : "");

// ---------------- setup pop-up ----------------
let keyTested = false;
let status = null;

async function openSetup(first) {
  status = await api("/api/status");
  $("key").value = "";
  $("key-saved").textContent = status.masked_key ? `A key is saved (${status.masked_key}). Leave the box empty to keep it.` : "";
  $("model").value = status.model || "";
  $("exports").value = status.using_sample ? "" : (status.exports_dir || "");
  $("company").value = status.using_sample ? "" : (status.company_dir || "");
  $("use-sample").checked = !!status.using_sample;
  $("use-sample").disabled = !status.sample_available;
  $("setup-cancel").hidden = !!first;
  $("setup-error").textContent = "";
  $("key-result").textContent = "";
  keyTested = false;
  updateSave();
  $("setup").showModal();
}

function updateSave() {
  const sample = $("use-sample").checked;
  $("exports").disabled = sample;
  $("company").disabled = sample;
  const foldersOk = sample || ($("exports").value.trim() && $("company").value.trim());
  $("setup-save").disabled = !(keyTested && foldersOk);
}

$("key").addEventListener("input", () => { keyTested = false; $("key-result").textContent = ""; updateSave(); });
$("model").addEventListener("input", () => { keyTested = false; updateSave(); });
$("use-sample").addEventListener("change", updateSave);

$("test-key").addEventListener("click", async () => {
  const out = $("key-result");
  if (!$("key").value.trim() && !(status && status.masked_key)) { out.textContent = "Paste a key first."; return; }
  out.textContent = "Testing…";
  $("test-key").disabled = true;
  try {
    const r = await api("/api/test-key", { key: $("key").value.trim(), model: $("model").value.trim() });
    keyTested = r.ok;
    out.textContent = r.ok ? "✓ Key works." : `✗ ${r.message}`;
    out.className = r.ok ? "ok" : "error";
  } catch (e) {
    out.textContent = `✗ ${e.message}`;
    out.className = "error";
  } finally {
    $("test-key").disabled = false;
    updateSave();
  }
});

async function checkFolder(kind) {
  const input = $(kind), note = $(`${kind}-check`);
  if (!input.value.trim()) { note.textContent = ""; updateSave(); return; }
  const r = await api("/api/check-folder", { path: input.value.trim(), kind: kind === "exports" ? "exports" : "company" });
  note.textContent = (r.ok ? "✓ " : "✗ ") + r.message;
  note.className = r.ok ? "hint ok" : "hint error";
  updateSave();
}
for (const kind of ["exports", "company"]) $(kind).addEventListener("change", () => checkFolder(kind));

for (const b of document.querySelectorAll(".pick")) {
  b.addEventListener("click", async () => {
    const target = b.dataset.target;
    const r = await api("/api/pick-folder", { title: target === "exports" ? "Folder with the SAP export files" : "Folder with the company's Excel files" });
    if (r.path) { $(target).value = r.path; checkFolder(target); }
  });
}

$("setup-cancel").addEventListener("click", () => $("setup").close());
$("open-settings").addEventListener("click", () => openSetup(false));

$("setup-save").addEventListener("click", async () => {
  $("setup-error").textContent = "";
  $("setup-save").disabled = true;
  $("setup-save").textContent = "Saving…";
  try {
    await api("/api/setup", {
      key: $("key").value.trim(), model: $("model").value.trim(), use_sample: $("use-sample").checked,
      exports_dir: $("exports").value.trim(), company_dir: $("company").value.trim(),
    });
    $("key").value = "";
    $("setup").close();
    await loadProducts();
  } catch (e) {
    $("setup-error").textContent = e.message;
  } finally {
    $("setup-save").textContent = "Save and start";
    updateSave();
  }
});

// ---------------- main page ----------------
async function loadProducts() {
  showMessage("Reading the files…");
  const sel = $("product");
  try {
    const r = await api("/api/products");
    sel.replaceChildren(...r.products.map((p) => el("option", { value: p.code, text: `${p.code}  ${p.name}` })));
    sel.disabled = false;
    $("ask").disabled = false;
    $("data-note").textContent = status && status.using_sample ? "Using the built-in sample data." : "";
    showMessage("");
  } catch (e) {
    showMessage(`Could not read the files: ${e.message} Check the folders in Settings.`, "error");
  }
}

$("ask").addEventListener("click", async () => {
  const product = $("product").value;
  $("ask").disabled = true;
  showMessage("");
  try {
    const c = await api(`/api/compare?product=${encodeURIComponent(product)}`);
    renderComparison(c);
    $("result").hidden = false;
    $("ai-body").replaceChildren();
    $("ai-note").textContent = "";
    $("ai-loading").hidden = false;
    const x = await api("/api/explain", { product });
    renderExplanation(x, c);
  } catch (e) {
    showMessage(e.message, "error");
  } finally {
    $("ai-loading").hidden = true;
    $("ask").disabled = false;
  }
});

const TONE = { explained: "ok", "partly explained": "warn", "no reason recorded": "warn", unexplained: "warn" };
const badge = (status) => el("span", { class: `badge badge-${TONE[status] || "plain"}`, text: first(status) });

function sources(citations) {
  const ids = citations.map((c) => c.id);
  return el("details", { class: "cites" },
    el("summary", { text: ids.length === 1 ? "1 supplier remark" : `${ids.length} supplier remarks` }),
    el("div", { class: "chips" }, ...ids.map((id) => el("span", { class: "chip", text: id }))));
}

function renderComparison(c) {
  $("r-title").textContent = `${c.product} ${c.description}`;
  $("k-old").textContent = `RM ${money(c.old_total)}`;
  $("k-new").textContent = `RM ${money(c.new_total)}`;
  $("d-old").textContent = day(c.old_date);
  $("d-new").textContent = day(c.new_date);
  $("k-delta").textContent = signed(c.delta);
  $("k-delta").className = Number(c.delta) > 0 ? "up" : Number(c.delta) < 0 ? "down" : "";
  $("k-pct").textContent = pct(c.pct);

  const allMatch = c.checks.every((x) => /: match$/.test(x));
  const checks = $("r-checks");
  checks.open = !allMatch;
  checks.querySelector("summary").replaceChildren(
    el("span", { class: `badge badge-${allMatch ? "ok" : "bad"}`, text: allMatch ? "Totals match SAP and last year's sheet" : "Totals need checking" }));
  checks.querySelector("ul").replaceChildren(...c.checks.map((x) => el("li", { text: first(x) })));

  const changed = c.items.filter((x) => x.status !== "unchanged");
  const biggest = Math.max(1, ...changed.map((i) => Math.abs(Number(i.share) || 0)));
  const body = $("items").querySelector("tbody");
  body.replaceChildren();
  for (const i of changed) {
    const id = `detail-${i.material}`;
    const button = el("button", { type: "button", class: "expander", "aria-expanded": "false", "aria-controls": id },
      el("span", { class: "chev", "aria-hidden": "true" }), el("span", {}, el("strong", { text: itemName(i.description) }), el("small", { text: i.material })));
    const share = el("td", { class: "share" }, el("span", { text: i.share == null ? "–" : `${i.share}%` }));
    if (i.share != null) {
      const bar = el("i", { class: Number(i.share) < 0 ? "less" : "", "aria-hidden": "true" });
      bar.style.width = `${(100 * Math.abs(Number(i.share))) / biggest}%`;
      share.append(el("div", { class: "bar" }, bar));
    }
    const row = el("tr", { class: "item-row" }, el("td", {}, button),
      el("td", { class: "num", text: money(i.value_old) }), el("td", { class: "num", text: money(i.value_new) }),
      el("td", { class: "num" }, el("span", { class: i.direction, text: signed(i.delta) }), el("div", { class: "muted", text: pct(i.pct) })),
      share, el("td", { class: "status", "data-item": i.material, text: "…" }));
    const detail = el("tr", { class: "detail", id, hidden: "" }, el("td", { colspan: "6" },
      el("div", { class: "detail-box" }, el("div", { class: "reasons", "data-reasons": i.material }), itemDetail(i))));
    row.addEventListener("click", () => {
      detail.hidden = !detail.hidden;
      button.setAttribute("aria-expanded", String(!detail.hidden));
    });
    body.append(row, detail);
  }

  const flags = $("flags");
  flags.replaceChildren();
  for (const i of c.items) for (const f of i.flags) {
    if (f.kind === "no_reply") continue;
    flags.append(el("li", {}, el("strong", { text: `${i.material} ` }), f.message, f.source ? el("div", { class: "muted", text: src(f.source) }) : null));
  }
  $("flags-h").textContent = `Data warnings (${flags.children.length})`;
  if (!flags.children.length) flags.append(el("li", { text: "None for this product." }));
}

function eventRow(e, left, right) {
  return el("tr", {}, el("td", { class: "nowrap" }, left), el("td", { class: "num" }, right),
    el("td", {}, el("q", { text: e.remark || "(blank)" }), e.note ? el("div", { class: "muted", text: first(e.note) }) : null),
    el("td", { class: "muted" }, `${e.id}, `, src(e.source)));
}

function itemDetail(i) {
  const box = el("details", { class: "prices" }, el("summary", { text: `Supplier prices (${i.suppliers.length})` }));
  const price = (p) => (p ? `${p.currency} ${p.price} ${Number(p.per) === 1 ? "each" : `per ${p.per}`}` : "none");
  for (const s of i.suppliers) {
    box.append(el("h3", { text: s.supplier }),
      el("p", { class: "muted", text: `${price(s.old)} last year, ${price(s.new)} now. ${first(s.status)}.${s.fx_effect && Number(s.fx_effect) !== 0 ? ` Exchange rate effect ${signed(s.fx_effect)} MYR for each piece.` : ""}` }));
    if (s.events.length) {
      box.append(el("div", { class: "table-scroll" }, el("table", { class: "compact" },
        el("thead", {}, el("tr", {}, el("th", { text: "Date" }), el("th", { class: "num", text: "Price change" }), el("th", { text: "Supplier remark" }), el("th", { text: "Where it is written" }))),
        el("tbody", {}, ...s.events.map((e) => eventRow(e, day(e.date), Number(e.pct) ? pct(e.pct) : "No change"))))));
    }
  }
  if (i.next_year.length) {
    box.append(el("h3", { text: "Likely next change (2027 quotes)" }), el("div", { class: "table-scroll" }, el("table", { class: "compact" },
      el("tbody", {}, ...i.next_year.map((e) => eventRow(e.pending ? { ...e, note: "No reply yet" } : e, e.supplier, `${e.currency} ${e.old_price ?? "–"} to ${e.new_price ?? "no price yet"}`))))));
  }
  return box;
}

function reasonList(i) {
  const box = el("div", {});
  if (i.comment) box.append(el("p", { class: "muted", text: i.comment }));
  if (!i.reasons.length) { box.append(el("p", { text: "No reason is recorded for this change." })); return box; }
  box.append(el("ul", { class: "reason-list" }, ...i.reasons.map((r) => el("li", {},
    el("q", { text: r.quote }), r.note ? el("span", { class: "badge badge-warn", text: r.note }) : null,
    el("div", { class: "muted" }, `${r.supplier || ""} `, el("span", { class: "src", text: `${r.id}, ${src(r.source)}` }))))));
  return box;
}

function renderExplanation(x, c) {
  const body = $("ai-body");
  body.replaceChildren();
  if (!x.used_ai) {
    body.append(el("div", { class: "banner warn", text: `${x.summary} (${x.error})` }));
    if (["auth", "no_key", "model"].includes(x.error_kind)) openSetup(false);
  } else {
    body.append(el("p", { class: "summary", text: x.summary }));
    const themes = x.themes.filter((t) => t.citations.length);
    if (themes.length) {
      body.append(el("h3", { text: "Main reasons" }), el("ul", { class: "feed themes" }, ...themes.map((t) => el("li", {},
        el("div", {}, el("strong", { text: t.theme }), el("div", { text: t.explanation })), sources(t.citations)))));
    }
  }
  const byItem = Object.fromEntries(x.items.map((i) => [i.item, i]));
  for (const cell of document.querySelectorAll("td.status")) cell.replaceChildren(badge(byItem[cell.dataset.item]?.status || "unexplained"));
  for (const box of document.querySelectorAll("[data-reasons]")) {
    const i = byItem[box.dataset.reasons];
    box.replaceChildren(el("h3", { text: "Reasons given" }), i ? reasonList(i) : el("p", { text: "No reason is recorded for this change." }));
  }
  if (x.warnings.length || x.rejected.length) {
    body.append(el("details", { class: "ai-checks" },
      el("summary", { text: `AI answer checks: ${x.rejected.length} citation(s) rejected, ${x.warnings.length} warning(s)` }),
      el("ul", {}, ...x.warnings.map((m) => el("li", { text: m })), ...x.rejected.map((r) => el("li", { text: `Rejected ${r.id}: ${r.note}` })))));
  }
  $("ai-note").textContent = x.used_ai ? `Every reason was checked against the files. Written by ${x.model} (${x.prompt_version}) in ${x.seconds} s, using ${x.input_tokens} tokens in and ${x.output_tokens} out.` : "";
}

// ---------------- start ----------------
(async () => {
  try {
    status = await api("/api/status");
    if (!status.configured) await openSetup(true);
    else await loadProducts();
  } catch (e) {
    showMessage(e.message, "error");
  }
})();
