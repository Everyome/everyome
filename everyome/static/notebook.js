/* The lab book: projects and folders of entries, protocols and a daily log per project (files kept by
   core/notebook.py as HTML). Loaded after app.js and uses its helpers. Everything happens in this page: entries are
   read and edited here with a word-processor style editor (fonts, colours, highlight, tables, checklists, images,
   plate maps, protocols). The sidebar becomes the folder tree while the lab book is open.
   Changes send the x-everyome header, which only this page can send (see server.py). */
"use strict";

const NB_HEAD = { "x-everyome": "notebook" };
// Intent: every call names the lab book it is for: "" is your own, otherwise a shared lab book (core/notebook.py).
const nbIn = (path, book = NB.book) => book ? `${path}${path.includes("?") ? "&" : "?"}book=${encodeURIComponent(book)}` : path;
const nbGet = (path, book) => api(nbIn(path, book));
const nbPost = (path, body, book) => api(nbIn(path, book), { method: "POST", body, headers: NB_HEAD });
// Where the lab book is: the folder shown, the file open (null = folder view; "" = new, not saved yet), whether it is
// being edited, a search, a list filter ("protocol"), the kind of new file, and whether the editor has unsaved work.
const NB = { book: "", books: [], mine: "", folder: "", entry: null, edit: false, q: "", kind: "", newKind: "entry", logNote: false, tree: null, root: "",
  open: new Set(), dirty: false, seed: "", docHandlers: [], run: null };
const KIND = { entry: "Entry", protocol: "Protocol", log: "Daily log" };

// ------------------------------------------------------------------ Markdown (analysis records, Copy for Benchling)
// Intent: the Record page still makes Markdown; this shows it and copies it as formatted text.
function nbMd(src, entryPath = "") {
  const url = u => /^https?:\/\//.test(u) ? u : entryPath && /^[^/]+_files\/[^/]+$/.test(u)
    ? `/api/notebook/file?path=${encodeURIComponent(entryPath)}&name=${encodeURIComponent(u.split("/")[1])}` : null;
  const inline = s => {
    let t = esc(s);
    t = t.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, u) => { const h = url(u); return h ? `<img src="${esc(h)}" alt="${alt}" style="max-width:100%">` : m; });
    t = t.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, txt, u) => { const h = url(u); return h ? `<a href="${esc(h)}" target="_blank" rel="noopener">${txt}</a>` : m; });
    return t.replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[^\w*])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>");
  };
  const out = [], L = src.replace(/\r/g, "").split("\n");
  let i = 0;
  const isList = l => /^\s*([-*+]|\d+[.)])\s+/.test(l);
  while (i < L.length) {
    const l = L[i], t = l.trim();
    if (!t) { i++; continue; }
    if (t.startsWith("```")) { const c = []; i++; while (i < L.length && !L[i].trim().startsWith("```")) c.push(L[i++]); i++; out.push(`<pre><code>${esc(c.join("\n"))}</code></pre>`); continue; }
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(t)) { out.push("<hr>"); i++; continue; }
    const h = t.match(/^(#{1,6})\s+(.*)/);
    if (h) { const n = Math.min(h[1].length, 4); out.push(`<h${n}>${inline(h[2])}</h${n}>`); i++; continue; }
    if (t.startsWith("|") && i + 1 < L.length && /^\s*\|?\s*:?-{2,}/.test(L[i + 1])) {
      const cells = r => r.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map(c => c.trim().replace(/\\\|/g, "|"));
      const hd = cells(L[i]); i += 2; const rows = [];
      while (i < L.length && L[i].trim().startsWith("|")) rows.push(cells(L[i++]));
      out.push(`<table><thead><tr>${hd.map(c => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${hd.map((_, k) => `<td>${inline(r[k] ?? "")}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    if (t.startsWith(">")) { const q = []; while (i < L.length && L[i].trim().startsWith(">")) q.push(L[i++].trim().replace(/^>\s?/, "")); out.push(`<blockquote>${inline(q.join(" "))}</blockquote>`); continue; }
    if (isList(l)) {
      const html = [], stack = [];
      while (i < L.length && (isList(L[i]) || (L[i].trim() && /^\s{2,}/.test(L[i]) && stack.length))) {
        const m = L[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
        if (!m) { html.push(" " + inline(L[i].trim())); i++; continue; }
        const depth = Math.floor(m[1].replace(/\t/g, "    ").length / 2), tag = /\d/.test(m[2]) ? "ol" : "ul";
        const box = m[3].match(/^\[([ xX])\]\s+(.*)$/);
        while (stack.length > depth + 1) html.push(`</li></${stack.pop()}>`);
        if (stack.length === depth + 1) html.push("</li>");
        while (stack.length < depth + 1) { html.push(box ? `<${tag} class="nb-check">` : `<${tag}>`); stack.push(tag); }
        html.push(box ? `<li data-checked="${box[1].trim() ? "true" : "false"}">${inline(box[2])}` : `<li>${inline(m[3])}`);
        i++;
      }
      while (stack.length) html.push(`</li></${stack.pop()}>`);
      out.push(html.join("")); continue;
    }
    const p = []; while (i < L.length && L[i].trim() && !/^(#{1,6}\s|```|\||>)/.test(L[i].trim()) && !isList(L[i])) p.push(L[i++].trim());
    out.push(`<p>${inline(p.join(" "))}</p>`);
  }
  return out.join("\n");
}

// Copy formatted text that pastes into Benchling (or Word, or email) with headings, lists, tables and colours.
async function nbCopy(html, plain) {
  // Intent: tick boxes are drawn by the lab book's style sheet, which Benchling doesn't have, so they become ☐ / ☑.
  const d = document.createElement("div"); d.innerHTML = html;
  d.querySelectorAll("ul.nb-check > li").forEach(li => li.insertAdjacentText("afterbegin", li.dataset.checked === "true" ? "☑ " : "☐ "));
  d.querySelectorAll(".nbonly").forEach(x => x.remove());
  const out = d.innerHTML;
  try {
    await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([out], { type: "text/html" }), "text/plain": new Blob([plain], { type: "text/plain" }) })]);
  } catch {
    // Intent: older browsers without ClipboardItem: copy the formatted text through a hidden selection.
    d.style.cssText = "position:fixed;left:-9999px"; document.body.appendChild(d);
    const r = document.createRange(); r.selectNodeContents(d); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
    document.execCommand("copy"); sel.removeAllRanges(); d.remove();
  }
  toast("Copied. In Benchling, open a new entry and paste.", true);
}
const copyForBenchling = (markdown, entryPath = "") => nbCopy(nbMd(markdown, entryPath), markdown);

// File the open run's record as an entry (Record page button). The modal is read before it closes.
async function nbAddRun() {
  NB.book = "";  // Intent: analysis records go to your own lab book; copy them to a shared one afterwards.
  const t = await api("/api/notebook");
  const opts = nbFolderOptions(t.tree);
  const folder0 = NB.folder || (opts[0] || [""])[0];
  const m = modal("Add to lab book", `<p>The run's protocol and methods draft become a dated entry, linked to the run.</p>
    <label class="field"><span>Folder</span><select id="nbpick">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === folder0 ? "selected" : ""}>${esc(l)}</option>`).join("")}<option value="">New project…</option></select></label>
    <label class="field" id="nbnewwrap" ${opts.length ? "hidden" : ""}><span>New project name</span><input type="text" id="nbnew" placeholder="e.g. Nematostella sex determination"></label>`,
    [{ text: "Cancel", value: false }, { text: "Add", value: true, primary: true }]);
  const sel = $("#nbpick"), nw = $("#nbnew"), wrap = $("#nbnewwrap");
  sel.onchange = () => { wrap.hidden = sel.value !== ""; };
  if (!(await m)) return;
  let folder = opts.length ? sel.value : "";
  if (!folder) {
    if (!nw.value.trim()) throw new Error("Give the new project a name.");
    folder = (await nbPost("/api/notebook/folder", { parent: "", name: nw.value.trim() })).path;
  }
  const e = await nbPost("/api/notebook/from-run", { folder });
  NB.folder = folder; NB.entry = e.path; NB.edit = false;
  toast("Added to the lab book.", true);
  return e;
}
function nbFolderOptions(tree) {
  const opts = [];
  const walk = (nodes, d) => nodes.forEach(n => { opts.push([n.path, `${"  ".repeat(d)}${d ? "└ " : ""}${n.name}`]); walk(n.children, d + 1); });
  walk(tree, 0);
  return opts;
}

// ------------------------------------------------------------------ showing an entry's HTML in the page
// Intent: files keep attachment links relative ("<name>_files/gel.png") so they open anywhere; in the page they are
// fetched through the API. data-src keeps the file's own link so the editor can put it back when saving.
function nbFix(root, entryPath) {
  if (window.EveryomePocket) { window.EveryomePocket.fixFiles(root, entryPath, NB.book); root.querySelectorAll("a[href]").forEach(a => { a.target = "_blank"; a.rel = "noopener"; }); return; }
  const fileUrl = u => nbIn(`/api/notebook/file?path=${encodeURIComponent(entryPath)}&name=${encodeURIComponent(u.split("/").pop())}`);
  root.querySelectorAll("img[src]").forEach(im => {
    const u = im.getAttribute("src");
    if (entryPath && /^[^/:]+_files\/[^/]+$/.test(u)) { im.dataset.src = u; im.src = fileUrl(u); }
  });
  root.querySelectorAll("a[href]").forEach(a => {
    const u = a.getAttribute("href");
    if (entryPath && /^[^/:]+_files\/[^/]+$/.test(u)) { a.dataset.src = u; a.href = fileUrl(u); }
    a.target = "_blank"; a.rel = "noopener";
  });
}
function nbShow(html, entryPath) {
  const d = document.createElement("div"); d.className = "nbdoc"; d.innerHTML = html || `<p class="muted">Empty.</p>`;
  nbFix(d, entryPath);
  // Intent: a table wider than the window scrolls sideways instead of squeezing its columns until words break.
  d.querySelectorAll("table:not(.nb-plate-grid)").forEach(t => {
    if (t.parentElement.closest("table")) return;
    const w = document.createElement("div"); w.className = "nbtablewrap"; t.before(w); w.appendChild(t);
  });
  return d;
}

// ------------------------------------------------------------------ sidebar: the folder tree
function nbSide(side) {
  const node = n => {
    const open = NB.open.has(n.path), here = NB.folder === n.path && !NB.q && !NB.kind;
    return `<li><div class="nbrow">${n.children.length ? `<button class="nbtwist" data-twist="${esc(n.path)}" aria-label="${open ? "Close" : "Open"} ${esc(n.name)}" aria-expanded="${open}">${open ? "▾" : "▸"}</button>` : `<span class="nbtwist"></span>`}
      <button data-folder="${esc(n.path)}" ${here ? 'aria-current="page"' : ""}>${esc(n.name)}${n.entries ? `<span class="tick">${n.entries}</span>` : ""}</button></div>
      ${n.children.length && open ? `<ol>${n.children.map(node).join("")}</ol>` : ""}</li>`;
  };
  const tree = NB.tree || [], bk = nbBook();
  // Intent: with a shared lab book set up, the sidebar starts with the books to switch between.
  const books = NB.books.length > 1 ? `<ol class="nbtree nbbooks" aria-label="Lab books">${NB.books.map(b => `<li><div class="nbrow"><span class="nbtwist" aria-hidden="true">${b.shared ? "⇄" : "✎"}</span>
      <button data-book="${esc(b.id)}" ${b.id === NB.book ? 'aria-current="page"' : ""} ${b.ok === false ? 'title="Not connected"' : ""}>${esc(b.name)}${b.shared ? `<span class="tick">${b.ok === false ? "not connected" : b.viewonly ? "view only" : "shared"}</span>` : ""}</button></div></li>`).join("")}</ol>` : "";
  side.innerHTML = `<div class="grp"><span class="medal" aria-hidden="true">✎</span><span class="label">Lab book</span></div>${books}
    <div style="padding:0 6px 8px"><input type="search" id="nbq" placeholder="Search ${esc(bk.shared ? bk.name : "the lab book")}" aria-label="Search ${esc(bk.shared ? bk.name : "the lab book")}" value="${esc(NB.q)}" style="width:100%"></div>
    <ol class="nbtree"><li><div class="nbrow"><span class="nbtwist"></span><button data-folder="" ${NB.folder === "" && !NB.q && !NB.kind ? 'aria-current="page"' : ""}>All entries</button></div></li>
      ${NB.mine ? `<li><div class="nbrow"><span class="nbtwist"></span><button data-folder="${esc(NB.mine)}" ${NB.folder === NB.mine && !NB.q && !NB.kind ? 'aria-current="page"' : ""}>My folder</button></div></li>` : ""}
      <li><div class="nbrow"><span class="nbtwist"></span><button data-kind="protocol" ${NB.kind === "protocol" && !NB.q ? 'aria-current="page"' : ""}>All protocols</button></div></li>
      ${tree.map(node).join("")}
      <li><div class="nbrow"><span class="nbtwist"></span><button data-kind="bin" ${NB.kind === "bin" && !NB.q ? 'aria-current="page"' : ""}>Bin</button></div></li></ol>
    ${bk.viewonly ? "" : `<div style="padding:10px 6px"><button class="btn small" id="nbnewproj">${bk.shared ? "New shared folder" : "New project"}</button></div>`}
    <p class="credit">Everyome was created by Helen R Horkan PhD. Please cite it when you use it.</p>`;
  side.onclick = e => {
    const tw = e.target.closest("[data-twist]"), f = e.target.closest("[data-folder]"), k = e.target.closest("[data-kind]"), bb = e.target.closest("[data-book]");
    if (tw) { const p = tw.dataset.twist; NB.open.has(p) ? NB.open.delete(p) : NB.open.add(p); nbSide(side); return; }
    if ((f || k || bb) && !nbLeaveOk()) return;
    if (bb) { nbSwitch(bb.dataset.book); return; }
    if (f) { NB.folder = f.dataset.folder; NB.kind = ""; NB.q = ""; nbReset(); nbOpenParents(NB.folder); go("notebook"); }
    if (k) { NB.kind = k.dataset.kind; NB.folder = ""; NB.q = ""; nbReset(); go("notebook"); }
    if (e.target.id === "nbnewproj") guarded(e.target, () => nbMakeFolder(""));
  };
  const q = $("#nbq", side);
  q.onkeydown = e => { if (e.key === "Enter" && nbLeaveOk()) { NB.q = q.value.trim(); NB.kind = ""; nbReset(); go("notebook"); } };
}
SIDES.notebook = nbSide;
// The open lab book's details ("" = your own), and switching to another one at its top.
function nbBook(id = NB.book) { return NB.books.find(b => b.id === id) || { id, name: id ? id : "My lab book", shared: !!id }; }
function nbSwitch(book, folder = "") {
  NB.book = book; NB.folder = folder; NB.kind = ""; NB.q = ""; NB.open = new Set(); nbReset();
  if (folder) nbOpenParents(folder);
  go("notebook");
}
// Intent: in a shared lab book each person's folder under People/ is changed only by them (the server checks too).
function nbFolderLocked(folder) {
  if (nbBook().viewonly) return "On a phone or iPad, shared lab books are view only. Copy what you need to your own lab book.";
  if (!NB.book) return "";
  const p = folder.split("/");
  if (p[0] !== "People") return "";
  if (p.length === 1) return "The People folder holds everyone's own folders.";
  return NB.mine && (folder === NB.mine || folder.startsWith(NB.mine + "/")) ? "" : `This is ${p[1]}'s folder. You can read and copy what's here.`;
}
function nbReset() { NB.entry = null; NB.edit = false; NB.logNote = false; NB.dirty = false; NB.run = null; }
function nbOpenParents(path) { const parts = path.split("/"); for (let k = 1; k < parts.length; k++) NB.open.add(parts.slice(0, k).join("/")); if (path) NB.open.add(path); }

// Intent: leaving the editor with unsaved changes asks first (sidebar, top bar, closing the tab).
function nbLeaveOk() {
  if (!(NB.edit && NB.dirty)) return true;
  if (!confirm("This has changes that aren't saved. Leave without saving?")) return false;
  NB.dirty = false; return true;
}
window.Everyome.leaveGuard = id => {
  if (!nbLeaveOk()) return false;
  if (id !== "notebook") NB.edit = false;
  return true;
};
window.addEventListener("beforeunload", e => { if (NB.edit && NB.dirty) { e.preventDefault(); e.returnValue = ""; } });
// Intent: Quit (app.js) asks about unsaved work: what it is, and a way to save it first.
window.Everyome.unsaved = () => (NB.edit && NB.dirty ? { what: NB.what || "an entry", save: () => NB.save(), discard: () => { NB.dirty = false; } } : null);
// Intent: the editor's document-wide listeners are removed when another page (or another editor) takes over.
function nbOnDoc(type, fn) { document.addEventListener(type, fn); NB.docHandlers.push([type, fn]); }
function nbOffDoc() { NB.docHandlers.forEach(([t, f]) => document.removeEventListener(t, f)); NB.docHandlers = []; }

// ------------------------------------------------------------------ the page
VIEWS.notebook = async el => {
  nbOffDoc();
  let t = await nbGet("/api/notebook");
  if (t.books && NB.book && !t.books.some(b => b.id === NB.book)) { NB.book = ""; nbReset(); t = await nbGet("/api/notebook"); }
  NB.tree = t.tree; NB.root = t.root; NB.books = t.books || []; NB.mine = t.mine || "";
  nbSide($("#side"));
  const bk = nbBook();
  if (t.error) {
    el.innerHTML = head("⇄", "Lab book", bk.name, "") + `<div class="empty"><p><b>${esc(t.error)}</b></p>
      <p class="small">Your own lab book is still here. Everything in ${esc(bk.name)} is on the lab drive, so it comes back as soon as the drive does.</p>
      <div class="row"><button class="btn primary" id="nbretry">Try again</button><button class="btn" id="nbmy">Open my lab book</button></div></div>`;
    $("#nbretry", el).onclick = () => go("notebook");
    $("#nbmy", el).onclick = () => nbSwitch("");
    return;
  }
  if (NB.run && NB.book) NB.run = null;  // Intent: protocols are only run from your own lab book.
  if (NB.run) return nbRun(el);
  if (NB.entry !== null) return NB.edit ? nbEditor(el) : nbEntry(el);
  if (NB.kind === "bin" && !NB.q) return nbBin(el);
  const qs = NB.q ? `q=${encodeURIComponent(NB.q)}` : NB.kind ? `kind=${NB.kind}` : `folder=${encodeURIComponent(NB.folder)}`;
  const all = (await nbGet(`/api/notebook/entries?${qs}`)).entries;
  const project = NB.q || NB.kind ? "" : NB.folder.split("/")[0];
  const log = project ? all.find(x => x.type === "log" && x.path === `${project}/daily-log.html`) : null;
  const list = all.filter(x => x !== log || nbBook().viewonly);
  const crumbs = NB.kind ? "All protocols" : NB.folder ? NB.folder.split("/").join(" › ") : "All entries";
  const find = (ns, p) => { for (const n of ns) { if (n.path === p) return n; const c = find(n.children, p); if (c) return c; } return null; };
  const subs = project ? (find(t.tree, NB.folder)?.children || []) : [];
  const locked = nbFolderLocked(NB.folder);
  const lede = NB.q ? `${list.length} match${list.length === 1 ? "es" : ""}.` : NB.kind ? "Reusable methods. An entry that uses one links to it and keeps a copy of the version used."
    : NB.folder ? (locked ? esc(locked) : "") : bk.viewonly ? `A view-only copy from your computer's last sync${bk.synced ? ` (${esc(bk.synced)})` : ""}. Copy anything you need into your own lab book.`
    : bk.shared ? `Shared with everyone who can reach <code>${esc(NB.root)}</code>. Everyone can read everything; your own folder is <b>${esc(NB.mine)}</b>. Protocols are run from a copy in your own lab book.`
    : `Everything, newest first. Kept as files in <code>${esc(NB.root)}</code>.`;
  const inPeople = project === "People";
  el.innerHTML = head(bk.shared ? "⇄" : "✎", bk.shared ? bk.name : "Lab book", NB.q ? `Search: ${NB.q}` : crumbs, lede) +
    `<div class="row" style="margin-bottom:14px">${project && !locked ? `<button class="btn primary" data-new="entry">New entry</button><button class="btn" data-new="protocol">New protocol</button><button class="btn" id="nbsub">New folder here</button>${NB.folder === NB.mine ? "" : `<button class="btn danger" id="nbdelf">${NB.folder.includes("/") ? "Delete folder" : "Delete project"}</button>`}` : ""}
      ${!NB.folder && !NB.q && !NB.kind && !bk.viewonly ? `<button class="btn primary" id="nbproj">${bk.shared ? "New shared folder" : "New project"}</button>` : ""}</div>` +
    (project && !inPeople && !bk.viewonly ? `<div class="nblog card"><div><span class="nbkind log">Daily log</span> <b>${esc(project)}</b>
        <span class="small muted">${log ? ` · last added ${esc(log.modified)}` : " · one running log for the project; each day gets its own section at the top."}</span></div>
        <div class="row"><button class="btn primary small" id="nblogadd">Add to today</button>${log ? `<button class="btn small" data-entry="${esc(log.path)}">Open log</button>` : ""}</div></div>` : "") +
    (subs.length ? `<div class="chips" style="margin-bottom:14px">${subs.map(n => `<button class="chip" data-sub="${esc(n.path)}">▸ ${esc(n.name)}</button>`).join("")}</div>` : "") +
    (!t.tree.length ? `<div class="empty"><p><b>Your lab book is empty.</b> Start with a project, for example one per research question, then add folders, entries and protocols inside it.</p>
        <p class="small">Every analysis's Record page can add its protocol here, and AI assistants such as Claude can add a summary of the day's work to a project's daily log (see the lab book guide).</p></div>`
      : list.length ? `<div class="nblist">${list.map(e => `<button class="nbitem" data-entry="${esc(e.path)}"><span class="nbdate mono">${esc(e.date)}</span>
          <span class="nbmain"><b>${e.type !== "entry" ? `<span class="nbkind ${e.type}">${KIND[e.type]}${e.type === "protocol" ? ` v${e.version}` : ""}</span> ` : ""}${esc(e.title)}</b>${NB.folder ? "" : `<span class="small muted"> · ${esc(e.path.split("/").slice(0, -1).join(" › "))}</span>`}
          <span class="small muted nbprev">${esc(e.preview)}</span></span>
          <span class="nbtags">${e.source && e.source !== "everyome" ? `<span class="tag">${esc(e.source.replace(/^everyome:/, ""))}</span>` : ""}${e.tags.filter(Boolean).map(x => `<span class="tag">${esc(x)}</span>`).join("")}</span></button>`).join("")}</div>`
      : `<div class="empty">${NB.q ? "Nothing matches." : NB.kind ? "No protocols yet. Open a project and choose New protocol." : "Nothing here yet."}</div>`);
  el.onclick = e => {
    const b = e.target.closest("[data-entry]"), sb = e.target.closest("[data-sub]"), nw = e.target.closest("[data-new]");
    if (b) { NB.entry = b.dataset.entry; NB.edit = false; go("notebook"); }
    if (sb) { NB.folder = sb.dataset.sub; nbOpenParents(NB.folder); go("notebook"); }
    if (nw) { NB.entry = ""; NB.newKind = nw.dataset.new; NB.seed = ""; NB.logNote = false; NB.edit = true; NB.dirty = false; go("notebook"); }
  };
  if ($("#nblogadd", el)) $("#nblogadd", el).onclick = () => { NB.entry = ""; NB.logNote = true; NB.edit = true; NB.dirty = false; go("notebook"); };
  if ($("#nbsub", el)) $("#nbsub", el).onclick = e => guarded(e.currentTarget, () => nbMakeFolder(NB.folder));
  if ($("#nbdelf", el)) $("#nbdelf", el).onclick = e => guarded(e.currentTarget, () => nbDeleteFolder(NB.folder, find(t.tree, NB.folder)));
  if ($("#nbproj", el)) $("#nbproj", el).onclick = e => guarded(e.currentTarget, () => nbMakeFolder(""));
};

// Ask for a name, make the folder, and open it.
async function nbMakeFolder(parent) {
  const m = modal(parent ? "New folder" : "New project", `<label class="field"><span>Name</span><input type="text" id="nbfname" placeholder="${parent ? "e.g. PCR" : "e.g. Nematostella sex determination"}"></label>
    <p class="small muted">${parent ? `Inside ${esc(parent.split("/").join(" › "))}.` : "A project is a top-level folder with its own daily log; you can make folders inside it."}</p>`,
    [{ text: "Cancel", value: false }, { text: "Create", value: true, primary: true }]);
  // Intent: modal() adds its dialog straight away; the inputs keep their values after it closes, so read them then.
  const inp = $("#nbfname"); inp.focus();
  if (!(await m)) return;
  const r = await nbPost("/api/notebook/folder", { parent, name: inp.value.trim() });
  NB.folder = r.path; NB.kind = ""; NB.q = ""; nbReset(); nbOpenParents(r.path); go("notebook");
}

async function nbEntry(el) {
  let e;
  try { e = await nbGet(`/api/notebook/entry?path=${encodeURIComponent(NB.entry)}`); }
  catch (err) { NB.entry = null; return VIEWS.notebook(el); }
  const folder = e.path.split("/").slice(0, -1).join("/");
  const bl = await api("/api/benchling/status").catch(() => ({}));
  const links = e.links.map(l => l.type === "run" ? `<span class="tag">run ${esc(l.run)}${l.module ? ` · ${esc(l.module)}` : ""}${l.project ? ` · project ${esc(l.project)}` : ""}</span>`
    : l.url ? `<a class="tag" href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.title || l.url)}</a>` : "").join(" ");
  const protos = e.protocols.map(p => `<button class="tag linkish" data-entry="${esc(p.path)}">Protocol: ${esc(p.title || p.path.split("/").pop())} · v${esc(p.version)}</button>`).join(" ");
  const badge = e.type !== "entry" ? `<span class="nbkind ${e.type}">${KIND[e.type]}${e.type === "protocol" ? ` v${e.version}` : ""}</span> ` : "";
  // Intent: what this lab book allows: a shared one's protocols are run from your own copy, other people's folders
  // (and everything on a phone's view-only copy) are read and copied, not changed.
  const bk = nbBook(), ro = e.readonly || (bk.viewonly ? nbFolderLocked(folder) : ""), cf = e.copied_from;
  const from = cf ? `<p class="small muted">Copied ${esc(String(cf.copied || "").slice(0, 10))} from <b>${esc(cf.book_name || "My lab book")}</b> · ${esc(String(cf.path || "").split("/").join(" › "))}${cf.version ? ` · version ${esc(cf.version)}` : ""}${cf.author ? ` · by ${esc(cf.author)}` : ""}</p>` : "";
  const runBtn = e.type !== "protocol" ? "" : bk.shared
    ? `<button class="btn primary" id="nbrunmine">Copy to my lab book to run it</button>`
    : `<button class="btn primary" id="nbrun">${nbRunDraft(e.path) ? `Carry on with the run (started ${esc(nbClock(nbRunDraft(e.path).started))})` : "Run this protocol"}</button>`;
  el.innerHTML = `<div class="kicker"><span class="medal" aria-hidden="true">${bk.shared ? "⇄" : "✎"}</span><span class="label">${bk.shared ? `${esc(bk.name)} › ` : ""}${esc(folder.split("/").join(" › "))}</span></div>
    <h1>${badge}${esc(e.title)}</h1>
    <p class="small muted">${e.type === "log" ? "Newest day first" : esc(e.date)} · ${esc(e.author)}${e.modified && e.modified !== e.created ? ` · changed ${esc(e.modified)}` : ""}${e.source && e.source !== "everyome" ? ` · from ${esc(e.source)}` : ""}
      ${e.tags.filter(Boolean).map(x => `<span class="tag">${esc(x)}</span>`).join(" ")} ${links} ${protos}</p>${from}
    ${ro ? `<p class="small nbnoprint"><b>Read only here.</b> ${esc(ro)}</p>` : ""}
    <div class="row" style="margin:12px 0 16px"><button class="btn" id="nbback">← ${esc(folder.split("/").pop())}</button>
      ${ro ? runBtn : e.type === "log" ? `<button class="btn primary" id="nblogadd">Add to today</button><button class="btn" id="nbedit">Edit log</button>`
        : e.type === "protocol" ? `${runBtn}<button class="btn" id="nbedit">Edit</button>`
        : `<button class="btn primary" id="nbedit">Edit</button>`}
      ${e.type === "protocol" && !bk.shared ? `<button class="btn" id="nbuse">Use in a new entry</button>` : ""}
      ${e.type === "log" ? "" : `<button class="btn" id="nbcopyto">Copy to…</button>`}
      <button class="btn" id="nbhist">Earlier versions</button>${e.type === "log" || ro ? "" : `<button class="btn" id="nbmove">Move</button>`}<button class="btn" id="nbprint">Print or save as PDF</button><button class="btn" id="nbcopy">Copy for Benchling</button>
      ${bl.signed_in ? `<button class="btn" id="nbbl">Send to Benchling</button>` : ""}${ro ? "" : `<button class="btn danger" id="nbdel">${e.type === "log" ? "Delete log" : "Delete"}</button>`}</div>
    <div class="nbsheet" id="nbsheet"></div>
    <p class="nbprintonly small">Printed ${esc(new Date().toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }))} from the Everyome lab book · ${esc(e.path)}${e.type === "protocol" ? ` · protocol version ${e.version}` : ""}</p>
    ${e.type === "protocol" ? `<h2 class="nbnoprint">Used in</h2>${e.used_in.length ? `<ul class="nbnoprint">${e.used_in.map(u => `<li><button class="linkish" data-entry="${esc(u.path)}">${esc(u.date)} · ${esc(u.title)}</button> <span class="small muted">used version ${esc(u.protocol_version)}${u.protocol_version !== e.version ? " (an earlier one)" : ""}</span></li>`).join("")}</ul>` : `<p class="small muted nbnoprint">No entry has used this protocol yet.</p>`}` : ""}
    ${e.attachments.length ? `<div class="nbnoprint" id="nbatt"><h2>Attachments</h2><ul>${e.attachments.map(a => `<li><a href="${esc(e.path.split("/").pop().replace(/\.(md|html)$/, ""))}_files/${esc(a)}">${esc(a)}</a></li>`).join("")}</ul></div>` : ""}
    ${NB.root ? `<p class="small muted nbnoprint" style="margin-top:14px">File: <code>${esc(NB.root)}/${esc(e.path)}</code></p>` : ""}`;
  $("#nbsheet", el).appendChild(nbShow(e.html, e.path));
  if ($("#nbatt", el)) nbFix($("#nbatt", el), e.path);
  el.onclick = ev => { const b = ev.target.closest("[data-entry]"); if (b) { NB.entry = b.dataset.entry; NB.edit = false; go("notebook"); } };
  $("#nbback", el).onclick = () => { NB.entry = null; NB.folder = folder; go("notebook"); };
  if ($("#nbedit", el)) $("#nbedit", el).onclick = () => { NB.edit = true; NB.logNote = false; NB.dirty = false; go("notebook"); };
  if ($("#nbcopyto", el)) $("#nbcopyto", el).onclick = ev => guarded(ev.currentTarget, () => nbCopyTo(e));
  if ($("#nbrunmine", el)) $("#nbrunmine", el).onclick = ev => guarded(ev.currentTarget, () => nbCopyTo(e, { book: "", run: true }));
  if ($("#nblogadd", el)) $("#nblogadd", el).onclick = () => { NB.folder = folder; NB.entry = ""; NB.logNote = true; NB.edit = true; NB.dirty = false; go("notebook"); };
  if ($("#nbrun", el)) $("#nbrun", el).onclick = () => { NB.run = e.path; NB.folder = folder; go("notebook"); };
  if ($("#nbuse", el)) $("#nbuse", el).onclick = ev => guarded(ev.currentTarget, async () => {
    const b = await nbGet(`/api/notebook/protocol-block?path=${encodeURIComponent(e.path)}`);
    NB.folder = folder; NB.entry = ""; NB.newKind = "entry"; NB.logNote = false; NB.seed = `<p><br></p>${b.html}`; NB.edit = true; NB.dirty = false; go("notebook");
  });
  $("#nbprint", el).onclick = () => nbPrint($("#nbsheet", el));
  $("#nbcopy", el).onclick = ev => guarded(ev.currentTarget, () => nbCopy(`<h1>${esc(e.title)}</h1>${e.html}`, `# ${e.title}\n\n${e.markdown}`));
  if ($("#nbbl", el)) $("#nbbl", el).onclick = ev => guarded(ev.currentTarget, async () => {
    const r = await api("/api/benchling/push/markdown", { method: "POST", body: { text: `# ${e.title}\n\n${e.markdown}` }, headers: { "x-everyome": "benchling" } });
    await modal("Sent to Benchling", `<p>New notebook entry: <a href="${esc(r.url || "#")}" target="_blank" rel="noopener">${esc(r.name)}</a></p>`, [{ text: "Done", value: true, primary: true }]);
  });
  $("#nbhist", el).onclick = ev => guarded(ev.currentTarget, async () => {
    const v = (await nbGet(`/api/notebook/history?path=${encodeURIComponent(e.path)}`)).versions;
    const m = modal("Earlier versions", v.length ? `<p class="small">Newest first. Every save keeps the version before it.</p>${v.map((x, k) => `<details><summary>${esc(x.modified || x.version)} · ${esc(x.title)}${e.type === "protocol" ? ` · v${x.number}` : ""}</summary><div data-ver="${k}"></div></details>`).join("")}`
      : "<p>No earlier versions: this hasn't been changed since it was made.</p>", [{ text: "Close", value: true, primary: true }]);
    document.querySelectorAll(".modal [data-ver]").forEach(d => d.appendChild(nbShow(v[+d.dataset.ver].html, e.path)));
    await m;
  });
  nbDeleteButton(el, e, folder);
  if ($("#nbmove", el)) $("#nbmove", el).onclick = ev => guarded(ev.currentTarget, async () => {
    const opts = nbFolderOptions(NB.tree);
    const m = modal("Move", `<label class="field"><span>Move to</span><select id="nbto">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === folder ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`,
      [{ text: "Cancel", value: false }, { text: "Move", value: true, primary: true }]);
    const sel = $("#nbto");
    if (!(await m) || sel.value === folder) return;
    const r = await nbPost("/api/notebook/entry/move", { path: e.path, folder: sel.value });
    NB.entry = r.path; NB.folder = sel.value; go("notebook"); toast("Moved.", true);
  });
}

// Copy to…: a copy of an entry or protocol (with its attachments) in any folder of any lab book: your own, a shared
// lab book, or this one. The copy has its own history and remembers where it came from. With run, the copy goes to
// your own lab book and opens in Run this protocol (shared protocols are only run from your own copy).
async function nbCopyTo(e, { book = null, run = false } = {}) {
  const here = NB.book, from = e.path.split("/").slice(0, -1).join("/");
  // Intent: phones keep shared lab books view only, so a copy there goes to the phone's own lab book.
  const targets = NB.books.filter(b => b.ok !== false && !b.viewonly && (book === null || b.id === book));
  if (!targets.length) targets.push({ id: "", name: "My lab book" });
  const start = book !== null ? book : here ? "" : (targets.find(b => b.shared) || targets[0]).id;
  const m = modal(run ? "Copy to your lab book to run it" : "Copy to…", `${run ? `<p>Protocols in a shared lab book are run from your own copy, so the run and its timers are kept with your lab book (and on your phone). Afterwards, use <b>Copy to…</b> on the run to share it here.</p>` : `<p>The copy is a file of its own: changing one doesn't change the other. It notes where it came from.</p>`}
    <label class="field" ${targets.length > 1 ? "" : "hidden"}><span>Lab book</span><select id="nbcbook">${targets.map(b => `<option value="${esc(b.id)}" ${b.id === start ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select></label>
    <label class="field"><span>Folder</span><select id="nbcfolder"><option>Loading…</option></select></label>
    <label class="field" id="nbcnewwrap" hidden><span>New folder name</span><input type="text" id="nbcnew" placeholder="e.g. Protocols"></label>`,
    [{ text: "Cancel", value: false }, { text: run ? "Copy and run" : "Copy", value: true, primary: true }]);
  const bookSel = $("#nbcbook"), sel = $("#nbcfolder"), nw = $("#nbcnew"), wrap = $("#nbcnewwrap");
  let mine = "";
  const fill = async () => {
    const t = await nbGet("/api/notebook", bookSel.value).catch(err => ({ tree: [], error: err.message }));
    mine = t.mine || "";
    const ok = path => { const p = path.split("/"); return !bookSel.value || p[0] !== "People" || (p.length > 1 && (path === mine || path.startsWith(mine + "/"))); };
    const opts = nbFolderOptions(t.tree || []).filter(([v]) => ok(v));
    const pick = bookSel.value === here && opts.some(([v]) => v === from) ? from : mine || (bookSel.value === here ? NB.folder : "") || (opts[0] || [""])[0];
    sel.innerHTML = t.error ? `<option value="">${esc(t.error)}</option>` : opts.map(([v, l]) => `<option value="${esc(v)}" ${v === pick ? "selected" : ""}>${esc(l)}</option>`).join("") +
      `<option value=":new">${bookSel.value ? "New shared folder…" : "New project…"}</option>`;
    wrap.hidden = sel.value !== ":new";
  };
  bookSel.onchange = fill; sel.onchange = () => { wrap.hidden = sel.value !== ":new"; };
  await fill();
  if (!(await m)) return;
  const to = bookSel.value;
  let folder = sel.value;
  if (folder === ":new") {
    if (!nw.value.trim()) throw new Error("Give the new folder a name.");
    folder = (await nbPost("/api/notebook/folder", { parent: "", name: nw.value.trim() }, to)).path;
  }
  if (!folder) throw new Error("Choose a folder to copy it to.");
  const r = await nbPost("/api/notebook/entry/copy", { path: e.path, to_book: to, folder });
  NB.book = to; NB.folder = folder; NB.kind = ""; NB.q = ""; nbReset(); nbOpenParents(folder);
  if (run) NB.run = r.path; else NB.entry = r.path;
  go("notebook");
  toast(`Copied to ${to ? nbBook(to).name : "your lab book"}.`, true);
}

// Intent: Delete moves the file to the Bin, where it can be restored; nothing is erased until the Bin is emptied.
function nbDeleteButton(el, e, folder) {
  const b = $("#nbdel", el); if (!b) return;
  b.onclick = ev => guarded(ev.currentTarget, async () => {
    const what = e.type === "protocol" ? "protocol" : e.type === "log" ? "daily log" : "entry";
    const used = e.type === "protocol" && e.used_in.length ? `<p class="small">${e.used_in.length} entr${e.used_in.length === 1 ? "y keeps its" : "ies keep their"} own copy of the version used, so they don't change.</p>` : "";
    const whole = e.type === "log" ? `<p class="small">That's every day in it. New notes added to today start a new log; restoring this one joins the two, day by day.</p>` : "";
    const ok = await modal(`Delete this ${what}?`, `<p><b>${esc(e.title)}</b>${e.attachments.length ? ` and its ${e.attachments.length} attachment${e.attachments.length === 1 ? "" : "s"}` : ""} will move to the Bin. You can restore ${e.attachments.length ? "them" : "it"} from the Bin in the lab book's sidebar.</p>${whole}${used}`,
      [{ text: "Cancel", value: false }, { text: "Move to Bin", value: true, primary: true }]);
    if (!ok) return;
    await nbPost("/api/notebook/entry/delete", { path: e.path });
    NB.entry = null; NB.folder = folder; go("notebook"); toast("Moved to the Bin.", true);
  });
}

// Intent: a whole folder or project goes to the Bin as one item, so Restore brings everything back together.
async function nbDeleteFolder(path, node) {
  const count = n => n ? n.entries + n.children.reduce((a, c) => a + count(c), 0) : 0, subs = n => n ? n.children.length + n.children.reduce((a, c) => a + subs(c), 0) : 0;
  const n = count(node), f = subs(node), what = path.includes("/") ? "folder" : "project", name = path.split("/").pop();
  const inside = [n ? `${n} file${n === 1 ? "" : "s"} (entries, protocols${what === "project" ? " and the daily log" : ""})` : "", f ? `${f} folder${f === 1 ? "" : "s"}` : ""].filter(Boolean).join(" and ");
  const ok = await modal(`Delete this ${what}?`, `<p><b>${esc(name)}</b>${inside ? `, with ${inside} inside,` : ""} will move to the Bin. You can restore it from the Bin in the lab book's sidebar, with everything in it.</p>`,
    [{ text: "Cancel", value: false }, { text: "Move to Bin", value: true, primary: true }]);
  if (!ok) return;
  await nbPost("/api/notebook/folder/delete", { path });
  NB.folder = path.split("/").slice(0, -1).join("/"); NB.kind = ""; nbReset(); go("notebook"); toast("Moved to the Bin.", true);
}

// The Bin: deleted entries and protocols, newest first, each with Restore and Delete for good.
async function nbBin(el) {
  const items = (await nbGet("/api/notebook/bin")).items;
  const where = window.EVERYOME_POCKET ? "Things deleted on this device wait here. Things deleted on your computer are in its Bin."
    : "Deleted entries, protocols, daily logs, folders and projects wait here, with their attachments and earlier versions, until you restore them or delete them for good. Things deleted on a paired phone or iPad come here too.";
  el.innerHTML = head("✎", "Lab book", "Bin", where) +
    (items.length ? `<div class="row" style="margin-bottom:14px"><button class="btn" id="nbempty">Empty Bin</button></div>
      <div class="nblist">${items.map(x => `<div class="nbitem"><span class="nbdate mono">${esc(x.date)}</span>
        <span class="nbmain"><b>${x.type !== "entry" ? `<span class="nbkind ${esc(x.type)}">${esc(x.type === "folder" ? (x.project ? "Project" : "Folder") : KIND[x.type] || x.type)}</span> ` : ""}${esc(x.title)}</b>
        <span class="small muted nbprev">${x.type === "folder" && x.project ? "A project" : `Was in ${esc(String(x.path).split("/").slice(0, x.type === "log" ? 1 : -1).join(" › "))}`} · deleted ${esc(x.deleted)}${x.deleted_by ? ` by ${esc(x.deleted_by)}` : ""}${x.files ? ` · ${x.files} attachment${x.files === 1 ? "" : "s"}` : ""}${x.preview ? ` · ${esc(x.preview)}` : ""}</span></span>
        <span class="row"><button class="btn small primary" data-restore="${esc(x.key)}">Restore</button><button class="btn small danger" data-purge="${esc(x.key)}">Delete for good</button></span></div>`).join("")}</div>`
      : `<div class="empty">The Bin is empty.</div>`);
  el.onclick = ev => {
    const r = ev.target.closest("[data-restore]"), p = ev.target.closest("[data-purge]");
    if (r) guarded(r, async () => {
      const e = await nbPost("/api/notebook/bin/restore", { key: r.dataset.restore });
      NB.kind = ""; NB.entry = e.type === "folder" ? null : e.path; NB.folder = e.type === "folder" ? e.path : e.path.split("/").slice(0, -1).join("/");
      nbOpenParents(NB.folder); go("notebook"); toast("Restored.", true);
    });
    if (p) guarded(p, async () => {
      const x = items.find(i => i.key === p.dataset.purge);
      const ok = await modal("Delete for good?", `<p><b>${esc(x ? x.title : "This file")}</b>${x && x.type === "folder" ? ", everything in it, and their" : ", its attachments and its"} earlier versions will be erased. This can't be undone.</p>`,
        [{ text: "Cancel", value: false }, { text: "Delete for good", value: true, primary: true }]);
      if (!ok) return;
      await nbPost("/api/notebook/bin/purge", { key: p.dataset.purge }); go("notebook"); toast("Deleted for good.", true);
    });
  };
  if ($("#nbempty", el)) $("#nbempty", el).onclick = ev => guarded(ev.currentTarget, async () => {
    const ok = await modal("Empty the Bin?", `<p>${items.length} file${items.length === 1 ? "" : "s"}, with ${items.length === 1 ? "its" : "their"} attachments and earlier versions, will be erased. This can't be undone.</p>`,
      [{ text: "Cancel", value: false }, { text: "Empty Bin", value: true, primary: true }]);
    if (!ok) return;
    await nbPost("/api/notebook/bin/purge", { all: true }); go("notebook"); toast("The Bin is empty.", true);
  });
}

// Print the open entry (or save it as a PDF from the print dialog). Protocol copies inside an entry are folded away
// on screen; they are opened for printing so the paper shows the version that was used, then folded back.
function nbPrint(sheet) {
  const closed = [...sheet.querySelectorAll("details:not([open])")];
  closed.forEach(d => { d.open = true; });
  const done = () => { closed.forEach(d => { d.open = false; }); window.removeEventListener("afterprint", done); };
  window.addEventListener("afterprint", done);
  window.print();
}

// ------------------------------------------------------------------ the editor
const NB_COLOURS = ["#1C1620", "#5A5260", "#6E1B2B", "#C0392B", "#D35400", "#B7950B", "#1E8449", "#117A65", "#1F618D", "#6C3483"];
const NB_MARKS = [["#FFF176", "yellow"], ["#C5E1A5", "green"], ["#B3E5FC", "blue"], ["#F8BBD0", "pink"], ["#FFCC80", "orange"], ["#E0E0E0", "grey"]];
const NB_SIZES = [["", "Size"], ["11px", "11"], ["13px", "13"], ["16px", "16"], ["18px", "18"], ["21px", "21"], ["24px", "24"], ["32px", "32"]];
const NB_FONTS = [["", "Font"], ["Georgia, serif", "Serif"], ["Helvetica, Arial, sans-serif", "Sans"], ["Menlo, Consolas, monospace", "Mono"]];

function nbToolbar() {
  const b = (cmd, label, title) => `<button type="button" class="nbtool" data-cmd="${cmd}" title="${esc(title)}" aria-label="${esc(title)}">${label}</button>`;
  const sep = `<span class="nbsep"></span>`;
  return `<div class="nbbar" role="toolbar" aria-label="Formatting">
    ${b("undo", "↶", "Undo (⌘Z)")}${b("redo", "↷", "Redo (⇧⌘Z)")}${sep}
    <select class="nbsel" data-sel="block" aria-label="Paragraph style"><option value="p">Normal text</option><option value="h1">Title</option><option value="h2">Heading</option><option value="h3">Subheading</option><option value="blockquote">Quote</option><option value="pre">Code</option></select>
    <select class="nbsel" data-sel="font" aria-label="Font">${NB_FONTS.map(([v, l]) => `<option value="${esc(v)}">${l}</option>`).join("")}</select>
    <select class="nbsel" data-sel="size" aria-label="Font size">${NB_SIZES.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>${sep}
    ${b("bold", "<b>B</b>", "Bold (⌘B)")}${b("italic", "<i>I</i>", "Italic (⌘I)")}${b("underline", "<u>U</u>", "Underline (⌘U)")}${b("strikeThrough", "<s>S</s>", "Strikethrough")}
    ${b("superscript", "x²", "Superscript")}${b("subscript", "x₂", "Subscript")}
    <span class="nbpop"><button type="button" class="nbtool" data-pop="colour" title="Text colour" aria-label="Text colour"><span class="nbA">A</span><span class="nbswatch" id="nbcolnow" style="background:#6E1B2B"></span></button>
      <span class="nbmenu" data-menu="colour" hidden>${NB_COLOURS.map(c => `<button type="button" data-colour="${c}" style="background:${c}" aria-label="Colour ${c}"></button>`).join("")}<label class="small">Other <input type="color" data-colourpick value="#6E1B2B"></label></span></span>
    <span class="nbpop"><button type="button" class="nbtool" data-pop="mark" title="Highlight" aria-label="Highlight"><span class="nbA" style="background:#FFF176">ab</span></button>
      <span class="nbmenu" data-menu="mark" hidden>${NB_MARKS.map(([c, n]) => `<button type="button" data-mark="${c}" style="background:${c}" aria-label="Highlight ${n}"></button>`).join("")}<button type="button" data-mark="transparent" aria-label="No highlight">✕</button></span></span>
    ${b("removeFormat", "T̸", "Clear formatting")}${sep}
    ${b("justifyLeft", "⇤", "Align left")}${b("justifyCenter", "↔︎", "Centre")}${b("justifyRight", "⇥", "Align right")}${sep}
    ${b("insertUnorderedList", "•≡", "Bulleted list")}${b("insertOrderedList", "1≡", "Numbered list")}${b("checklist", "☑︎", "Checklist")}
    ${b("outdent", "⇠", "Decrease indent")}${b("indent", "⇢", "Increase indent")}${sep}
    ${b("link", "🔗", "Link")}${b("table", "▦", "Table")}${b("plate", "⠿", "Plate map")}${b("protocol", "📋", "Add a protocol")}
    <label class="nbtool" title="Image or file" aria-label="Image or file">📎<input type="file" id="nbfile" hidden></label>${b("insertHorizontalRule", "―", "Line")}
  </div>
  <div class="nbtablebar" id="nbtablebar" hidden><span class="small muted">Table:</span>
    <button type="button" class="btn small" data-tb="rowAbove">+ row above</button><button type="button" class="btn small" data-tb="rowBelow">+ row below</button>
    <button type="button" class="btn small" data-tb="colLeft">+ column left</button><button type="button" class="btn small" data-tb="colRight">+ column right</button>
    <button type="button" class="btn small" data-tb="delRow">− row</button><button type="button" class="btn small" data-tb="delCol">− column</button>
    <span class="nbpop"><button type="button" class="btn small" data-pop="cell">Cell colour</button><span class="nbmenu" data-menu="cell" hidden>${NB_MARKS.map(([c, n]) => `<button type="button" data-cell="${c}" style="background:${c}" aria-label="Shade ${n}"></button>`).join("")}<button type="button" data-cell="" aria-label="No shading">✕</button></span></span>
    <button type="button" class="btn small" data-tb="delTable">Delete table</button></div>`;
}

async function nbEditor(el) {
  const isNew = NB.entry === "", logNote = isNew && NB.logNote;
  const kind = logNote ? "log" : isNew ? NB.newKind : null;
  let e = isNew ? { title: "", html: NB.seed || "", tags: [], path: "", type: kind, version: 0 } : await nbGet(`/api/notebook/entry?path=${encodeURIComponent(NB.entry)}`);
  NB.seed = "";
  const folder = isNew ? NB.folder : e.path.split("/").slice(0, -1).join("/");
  const project = folder.split("/")[0];
  const what = logNote ? `Add to today's log · ${project}` : isNew ? `New ${KIND[kind].toLowerCase()}` : `Edit ${KIND[e.type].toLowerCase()}`;
  el.innerHTML = head("✎", folder.split("/").join(" › "), what, "") +
    `<div class="nbedit">${logNote ? `<p class="small muted">This goes into today's section at the top of the project's daily log, with the time.</p>`
      : `<input type="text" id="nbtitle" class="nbtitle" value="${esc(e.title)}" placeholder="${e.type === "protocol" ? "Protocol name, e.g. Sex-candidate PCR (Phusion Green)" : "Title, e.g. Sex-candidate PCR, founders"}" aria-label="Title">
      ${e.type === "log" ? "" : `<label class="nbtagrow"><span class="small muted">Tags</span><input type="text" id="nbtags" value="${esc(e.tags.filter(Boolean).join(", "))}" placeholder="separate with commas"></label>`}`}
      ${nbToolbar()}
      <div class="nbsheet"><div class="nbdoc nbpage" id="nbpage" contenteditable="true" spellcheck="true" aria-label="Text" role="textbox" aria-multiline="true"></div></div>
      <div class="row nbsave"><button class="btn primary" id="nbsave">${logNote ? "Add to log" : "Save"}</button><button class="btn" id="nbcancel">Cancel</button>
        <span class="small muted" id="nbstate" style="margin-left:auto">${e.type === "protocol" && !isNew ? `Saving makes version ${e.version + 1}; entries keep the version they used.` : (matchMedia("(pointer:coarse)").matches ? "" : "⌘S saves.")}</span></div></div>`;
  const page = $("#nbpage", el);
  page.innerHTML = e.html || "<p><br></p>";
  nbFix(page, e.path);
  nbLockBlocks(page);
  document.execCommand("defaultParagraphSeparator", false, "p");
  const dirty = () => { NB.dirty = true; $("#nbstate", el).textContent = "Not saved yet."; };
  page.addEventListener("input", dirty);
  ["#nbtitle", "#nbtags"].forEach(s => { if ($(s, el)) $(s, el).addEventListener("input", dirty); });

  // Intent: toolbar buttons and dialogs act on the text that was selected before they took focus.
  let range = null;
  const keep = () => { const s = getSelection(); if (s.rangeCount && page.contains(s.anchorNode)) range = s.getRangeAt(0).cloneRange(); };
  nbOnDoc("selectionchange", () => { keep(); nbTableBar(el, page); });
  nbOnDoc("click", ev => { if (!ev.target.closest(".nbpop")) el.querySelectorAll(".nbmenu").forEach(x => x.hidden = true); });
  const restore = () => { page.focus(); if (range) { const s = getSelection(); s.removeAllRanges(); s.addRange(range); } };
  const insert = html => {
    restore();
    const s = getSelection();
    if (!s.rangeCount || !page.contains(s.anchorNode)) page.insertAdjacentHTML("beforeend", html);
    else {
      const r = s.getRangeAt(0); r.deleteContents();
      // Intent: a block (table, plate, protocol) goes after the paragraph the cursor is in, not inside it.
      let at = r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement;
      while (at && at.parentElement !== page) at = at.parentElement;
      const frag = r.createContextualFragment(html);
      if (at && at !== page && /^<(table|figure|details|hr|section|p)/.test(html.trim())) at.after(frag); else r.insertNode(frag);
    }
    nbLockBlocks(page); dirty();
  };
  // Intent: colours and fonts as styles; bold, italic and the rest as plain tags, which Markdown and Benchling understand.
  const cmd = (c, v = null) => { restore(); document.execCommand("styleWithCSS", false, ["foreColor", "hiliteColor", "fontName"].includes(c)); document.execCommand(c, false, v); keep(); dirty(); };

  const bar = $(".nbbar", el);
  bar.addEventListener("mousedown", ev => { if (ev.target.closest("button")) ev.preventDefault(); });  // keep the selection
  bar.addEventListener("click", ev => {
    const pop = ev.target.closest("[data-pop]");
    if (pop) { const m = $(`[data-menu="${pop.dataset.pop}"]`, el); const was = m.hidden; el.querySelectorAll(".nbmenu").forEach(x => x.hidden = true); m.hidden = !was; return; }
    const col = ev.target.closest("[data-colour]"), mk = ev.target.closest("[data-mark]");
    if (col) { cmd("foreColor", col.dataset.colour); $("#nbcolnow", el).style.background = col.dataset.colour; col.closest(".nbmenu").hidden = true; return; }
    if (mk) { cmd("hiliteColor", mk.dataset.mark); mk.closest(".nbmenu").hidden = true; return; }
    const b = ev.target.closest("[data-cmd]"); if (!b) return;
    const c = b.dataset.cmd;
    if (c === "checklist") return nbChecklist(page, restore, dirty);
    if (c === "link") return guarded(null, () => nbLink(restore, cmd));
    if (c === "table") return guarded(null, () => nbTableDialog(insert));
    if (c === "plate") return guarded(null, async () => { const h = await nbPlateDialog(null); if (h) insert(h); });
    if (c === "protocol") return guarded(null, async () => { const h = await nbProtocolDialog(e.path); if (h) insert(h); });
    cmd(c);
  });
  $("[data-colourpick]", el).onchange = ev => { cmd("foreColor", ev.target.value); $("#nbcolnow", el).style.background = ev.target.value; };
  bar.querySelectorAll("select").forEach(s => s.addEventListener("change", () => {
    const v = s.value;
    if (s.dataset.sel === "block") cmd("formatBlock", v);
    if (s.dataset.sel === "font" && v) cmd("fontName", v);
    if (s.dataset.sel === "size" && v) {
      // Intent: execCommand only knows sizes 1-7; mark the text with size 7, then give it the size chosen.
      restore(); document.execCommand("styleWithCSS", false, false); document.execCommand("fontSize", false, "7");
      page.querySelectorAll('font[size="7"]').forEach(f => { const sp = document.createElement("span"); sp.style.fontSize = v; sp.append(...f.childNodes); f.replaceWith(sp); });
      keep(); dirty();
    }
    s.selectedIndex = 0; page.focus();
  }));
  const tbar = $("#nbtablebar", el);
  tbar.addEventListener("mousedown", ev => { if (ev.target.closest("button")) ev.preventDefault(); });
  tbar.addEventListener("click", ev => {
    if (ev.target.closest("[data-pop]")) { const m = $(`[data-menu="cell"]`, el); m.hidden = !m.hidden; return; }
    const cell = nbCurrentCell(page); if (!cell) return;
    const sh = ev.target.closest("[data-cell]");
    if (sh) { cell.style.backgroundColor = sh.dataset.cell; sh.closest(".nbmenu").hidden = true; dirty(); return; }
    const t = ev.target.closest("[data-tb]"); if (t) { nbTableEdit(cell, t.dataset.tb); dirty(); nbTableBar(el, page); }
  });

  // Tick boxes toggle when their box is clicked; plate maps open their editor; Tab indents lists and moves through tables.
  page.addEventListener("click", ev => {
    const li = ev.target.closest("ul.nb-check > li");
    if (li && ev.target === li && ev.offsetX < 24) { li.dataset.checked = li.dataset.checked === "true" ? "false" : "true"; dirty(); }
    if (ev.target.closest("[data-unlink]")) { ev.preventDefault(); ev.target.closest("details.nb-protocol").remove(); dirty(); return; }
    const plate = ev.target.closest("figure.nb-plate");
    if (plate && !plate.closest(".nb-protocol")) guarded(null, async () => {
      const h = await nbPlateDialog(plate);
      if (h === null) return;
      if (h === "") plate.remove(); else { plate.insertAdjacentHTML("afterend", h); plate.remove(); }
      nbLockBlocks(page); dirty();
    });
  });
  page.addEventListener("keydown", ev => {
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "s") { ev.preventDefault(); $("#nbsave", el).click(); }
    if (ev.key === "Tab") {
      const cell = nbCurrentCell(page);
      if (cell) {
        ev.preventDefault();
        const cells = [...cell.closest("table").querySelectorAll("td,th")], n = cells[cells.indexOf(cell) + (ev.shiftKey ? -1 : 1)];
        if (n) { const r = document.createRange(); r.selectNodeContents(n); r.collapse(false); getSelection().removeAllRanges(); getSelection().addRange(r); }
        return;
      }
      const a = getSelection().anchorNode;
      if ((a?.nodeType === 1 ? a : a?.parentElement)?.closest("li")) { ev.preventDefault(); cmd(ev.shiftKey ? "outdent" : "indent"); }
    }
  });
  // Images pasted or dropped (a gel photo, a screenshot) are saved as attachments next to the entry.
  const upload = async f => {
    if (logNote) throw new Error("Add the note first, then use Edit log to add images.");
    if (!e.path) await saveDraft();
    let d;
    // Intent: on a phone or iPad the file is kept on the device and goes to the computer at the next sync.
    if (window.EveryomePocket) d = await window.EveryomePocket.attach(e.path, f);
    else {
      const fd = new FormData(); fd.append("file", f);
      const r = await fetch(nbIn(`/api/notebook/attach?path=${encodeURIComponent(e.path)}`), { method: "POST", body: fd, headers: NB_HEAD });
      d = await r.json(); if (!r.ok) throw new Error(d.detail || "Upload failed.");
    }
    insert(`${d.html} `); nbFix(page, e.path);
    toast(`Attached ${d.name}.`, true);
  };
  page.addEventListener("paste", ev => {
    const f = [...(ev.clipboardData?.files || [])].find(x => x.type.startsWith("image/"));
    if (f) { ev.preventDefault(); keep(); guarded(null, () => upload(f)); }
  });
  page.addEventListener("drop", ev => {
    const f = ev.dataTransfer?.files?.[0];
    if (f) { ev.preventDefault(); const r = document.caretRangeFromPoint?.(ev.clientX, ev.clientY); if (r) range = r; guarded(null, () => upload(f)); }
  });
  $("#nbfile", el).onchange = ev => { const f = ev.target.files[0]; ev.target.value = ""; if (f) guarded(null, () => upload(f)); };

  // Intent: what goes to the file: attachment links put back to the file's own form, editor-only parts removed.
  const html = () => {
    const c = page.cloneNode(true);
    c.querySelectorAll("[data-src]").forEach(x => { x.setAttribute(x.tagName === "IMG" ? "src" : "href", x.dataset.src); x.removeAttribute("data-src"); });
    c.querySelectorAll("[contenteditable]").forEach(x => x.removeAttribute("contenteditable"));
    c.querySelectorAll(".nbonly").forEach(x => x.remove());
    c.querySelectorAll("a").forEach(a => { a.removeAttribute("target"); a.removeAttribute("rel"); });
    return c.innerHTML;
  };
  const fields = () => ({ title: $("#nbtitle", el)?.value.trim() ?? "", tags: ($("#nbtags", el)?.value || "").split(",").map(x => x.trim()).filter(Boolean) });
  // A new entry is saved quietly the first time a file is attached, so the file has somewhere to go.
  async function saveDraft() {
    const f = fields();
    if (!f.title) throw new Error("Give it a title first, so the attachment has an entry to belong to.");
    e = await nbPost("/api/notebook/entry", { folder, type: kind, html: html(), ...f });
    NB.entry = e.path;
    $("#nbstate", el).textContent = "Saved a first version so the file can be attached.";
  }
  $("#nbcancel", el).onclick = () => { if (!nbLeaveOk()) return; NB.edit = false; NB.logNote = false; if (NB.entry === "") NB.entry = null; go("notebook"); };
  // Intent: one save, used by the Save button and by Quit ("Save and quit").
  NB.save = async () => {
    let r;
    if (logNote) r = await nbPost("/api/notebook/log", { project, html: html() });
    else if (!e.path) r = await nbPost("/api/notebook/entry", { folder, type: kind, html: html(), ...fields() });
    else {
      try { r = await nbPost("/api/notebook/entry/update", { path: e.path, html: html(), ...fields(), base_version: e.version }); }
      catch (err) {
        if (err.status !== 409) throw err;
        // Intent: someone else saved this file while it was open here (most likely on a shared lab drive). Theirs is
        // kept; this version can be saved next to it as a copy, so neither is lost.
        const keep = await modal("Saved by someone else meanwhile", `<p>${esc(err.message)}</p>
          <p>Saving now would replace their changes. Save yours next to it as a separate copy instead, then compare the two.</p>`,
          [{ text: "Keep editing", value: false }, { text: "Save mine as a copy", value: true, primary: true }]);
        if (!keep) { const stop = new Error("Not saved yet."); stop.quiet = true; throw stop; }
        const f = fields();
        r = await nbPost("/api/notebook/entry", { folder, type: e.type === "protocol" ? "protocol" : "entry", html: html(), ...f, title: `${f.title || e.title} (my version)` });
      }
    }
    // Intent: a later save from this editor (Save after "Save and quit", say) builds on the version just saved.
    if (!logNote) e = r;
    NB.dirty = false;
    return r;
  };
  NB.what = logNote ? "a note for today's log" : `“${fields().title || "Untitled"}”`;
  if ($("#nbtitle", el)) $("#nbtitle", el).addEventListener("input", () => { NB.what = `“${fields().title || "Untitled"}”`; });
  $("#nbsave", el).onclick = ev => guarded(ev.currentTarget, async () => {
    const r = await NB.save();
    NB.entry = r.path; NB.edit = false; NB.logNote = false; go("notebook"); toast(logNote ? "Added to today's log." : "Saved.", true);
  });
  page.focus();
}

// Plate maps and protocol copies are edited through their own dialogs, so the text editor leaves them whole.
function nbLockBlocks(page) {
  page.querySelectorAll("figure.nb-plate, details.nb-protocol").forEach(b => {
    b.contentEditable = "false";
    if (b.matches("details.nb-protocol") && !b.querySelector(".nbonly")) {
      b.querySelector("summary")?.insertAdjacentHTML("beforeend", ` <button type="button" class="btn small nbonly" data-unlink title="Take this protocol out of the entry">Remove</button>`);
    }
    if (b.matches("figure.nb-plate")) b.title = "Click to edit the plate map";
  });
}

function nbChecklist(page, restore, dirty) {
  restore();
  const at = () => { const a = getSelection().anchorNode; return a?.nodeType === 1 ? a : a?.parentElement; };
  if (!at()?.closest("ul")) document.execCommand("insertUnorderedList");
  const ul = at()?.closest("ul");
  if (!ul || !page.contains(ul)) return;
  if (ul.classList.contains("nb-check")) { ul.classList.remove("nb-check"); ul.querySelectorAll(":scope > li").forEach(x => x.removeAttribute("data-checked")); }
  else { ul.classList.add("nb-check"); ul.querySelectorAll(":scope > li").forEach(x => { if (!x.dataset.checked) x.dataset.checked = "false"; }); }
  dirty();
}

async function nbLink(restore, cmd) {
  restore();
  const sel = getSelection().toString();
  const m = modal("Link", `<label class="field"><span>Web address</span><input type="url" id="nburl" placeholder="https://doi.org/…"></label>
    ${sel ? "" : `<label class="field"><span>Text to show</span><input type="text" id="nburltext"></label>`}`, [{ text: "Cancel", value: false }, { text: "Add link", value: true, primary: true }]);
  const u = $("#nburl"), tx = $("#nburltext"); u.focus();
  if (!(await m)) return;
  const url = u.value.trim();
  if (!/^(https?:|mailto:)/i.test(url)) throw new Error("Use an address starting with https://");
  if (sel) cmd("createLink", url);
  else cmd("insertHTML", `<a href="${esc(url)}">${esc(tx.value.trim() || url)}</a>&nbsp;`);
}

// ------------------------------------------------------------------ tables
async function nbTableDialog(insert) {
  const m = modal("Table", `<div class="row"><label class="field"><span>Rows</span><input type="number" id="nbtr" min="1" max="60" value="3"></label>
    <label class="field"><span>Columns</span><input type="number" id="nbtc" min="1" max="20" value="3"></label></div>
    <label class="check"><input type="checkbox" id="nbth" checked> First row is a header</label>`, [{ text: "Cancel", value: false }, { text: "Add table", value: true, primary: true }]);
  const R = $("#nbtr"), C = $("#nbtc"), H = $("#nbth");
  if (!(await m)) return;
  const r = Math.max(1, Math.min(60, +R.value || 3)), c = Math.max(1, Math.min(20, +C.value || 3));
  const row = tag => `<tr>${`<${tag}><br></${tag}>`.repeat(c)}</tr>`;
  insert(`<table>${H.checked ? `<thead>${row("th")}</thead>` : ""}<tbody>${row("td").repeat(H.checked ? Math.max(1, r - 1) : r)}</tbody></table><p><br></p>`);
}
function nbCurrentCell(page) {
  const n = getSelection().anchorNode, c = n && (n.nodeType === 1 ? n : n.parentElement)?.closest("td,th");
  return c && page.contains(c) && !c.closest(".nb-plate,.nb-protocol") ? c : null;
}
function nbTableBar(el, page) { const b = $("#nbtablebar", el); if (b) b.hidden = !nbCurrentCell(page); }
function nbTableEdit(cell, op) {
  const tr = cell.parentElement, table = cell.closest("table"), idx = [...tr.children].indexOf(cell);
  const blank = tag => { const x = document.createElement(tag); x.innerHTML = "<br>"; return x; };
  const inHead = r => r.parentElement.tagName === "THEAD";
  if (op === "rowAbove" || op === "rowBelow") {
    const n = document.createElement("tr");
    [...tr.children].forEach(() => n.appendChild(blank(inHead(tr) && op === "rowAbove" ? "th" : "td")));
    if (inHead(tr) && op === "rowBelow") (table.tBodies[0] || table.createTBody()).prepend(n);
    else if (op === "rowAbove") tr.before(n); else tr.after(n);
  }
  if (op === "colLeft" || op === "colRight") table.querySelectorAll("tr").forEach(r => {
    const ref = r.children[idx], x = blank(inHead(r) ? "th" : "td");
    if (!ref) r.appendChild(x); else if (op === "colLeft") ref.before(x); else ref.after(x);
  });
  if (op === "delRow") { tr.remove(); if (!table.querySelector("tr")) table.remove(); }
  if (op === "delCol") { table.querySelectorAll("tr").forEach(r => r.children[idx]?.remove()); if (!table.querySelector("td,th")) table.remove(); }
  if (op === "delTable") table.remove();
}

// ------------------------------------------------------------------ plate maps
const NB_PLATES = { 6: [2, 3], 12: [3, 4], 24: [4, 6], 48: [6, 8], 96: [8, 12], 384: [16, 24] };
const NB_GROUPS = [["Sample", "#9CC3E6"], ["Positive control", "#A9D18E"], ["Negative control", "#F4B183"], ["NTC (no template)", "#D9D9D9"], ["Standard", "#FFE699"], ["Blank", "#FFFFFF"]];
const nbRowName = i => String.fromCharCode(65 + i);

// The static table that goes into the file (so the plate reads in any browser and pastes into Benchling), with the
// plate's data alongside it so it can be edited again.
function nbPlateHtml(p) {
  const [R, C] = NB_PLATES[p.format];
  const used = new Set(Object.values(p.wells).map(w => w.g));
  const fg = c => { const n = parseInt(c.slice(1), 16); return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000 < 140 ? "#FFFFFF" : "#1C1620"; };
  let t = `<table class="nb-plate-grid nb-plate-${p.format}"><thead><tr><th></th>${Array.from({ length: C }, (_, c) => `<th>${c + 1}</th>`).join("")}</tr></thead><tbody>`;
  for (let r = 0; r < R; r++) {
    t += `<tr><th>${nbRowName(r)}</th>`;
    for (let c = 0; c < C; c++) {
      const w = p.wells[`${nbRowName(r)}${c + 1}`], g = w && p.groups[w.g];
      t += g ? `<td style="background-color: ${g.colour}; color: ${fg(g.colour)}">${esc(w.label || "")}</td>` : `<td></td>`;
    }
    t += "</tr>";
  }
  t += "</tbody></table>";
  const legend = p.groups.map((g, i) => used.has(i) ? `<span class="nb-key"><span style="background-color: ${g.colour}">&nbsp;&nbsp;&nbsp;&nbsp;</span> ${esc(g.name)}</span>` : "").filter(Boolean).join(" &nbsp; ");
  return `<figure class="nb-plate" data-plate="${esc(JSON.stringify(p))}"><figcaption><b>${esc(p.title || "Plate")}</b> · ${p.format}-well plate</figcaption>${t}${legend ? `<p class="nb-plate-legend">${legend}</p>` : ""}</figure><p><br></p>`;
}

// Returns the plate's HTML, "" to remove the plate, or null if cancelled.
async function nbPlateDialog(fig) {
  let p = null;
  try { p = fig ? JSON.parse(fig.dataset.plate) : null; } catch { p = null; }
  p = p || { format: 96, title: "", groups: NB_GROUPS.map(([name, colour]) => ({ name, colour })), wells: {} };
  let g = 0, counter = 1, painting = false;
  const m = modal(fig ? "Edit plate map" : "Plate map", `<div class="nbplatebox">
    <div class="row"><label class="field"><span>Name</span><input type="text" id="pltitle" value="${esc(p.title)}" placeholder="e.g. Sex-candidate PCR, plate 1"></label>
      <label class="field"><span>Plate</span><select id="plformat">${Object.keys(NB_PLATES).map(f => `<option value="${f}" ${+f === p.format ? "selected" : ""}>${f}-well</option>`).join("")}</select></label></div>
    <p class="small muted">Pick a group, type a label, then click wells or drag across them. Click a row letter or column number to fill the whole row or column.</p>
    <div class="nbgroups" id="plgroups"></div>
    <div class="row"><label class="field"><span>Label</span><input type="text" id="pllabel" placeholder="e.g. Male or F1"></label>
      <label class="check"><input type="checkbox" id="plauto" checked> Number automatically (Male 1, Male 2…)</label></div>
    <div class="nbplatewrap" id="plgrid"></div></div>`,
    [{ text: "Cancel", value: null }, ...(fig ? [{ text: "Remove plate", value: "" }] : []), { text: fig ? "Save plate" : "Add plate", value: true, primary: true }]);
  const G = $("#plgroups"), grid = $("#plgrid"), L = $("#pllabel"), A = $("#plauto"), F = $("#plformat"), T = $("#pltitle");
  const drawGroups = () => {
    G.innerHTML = p.groups.map((x, i) => `<span class="nbgroup ${i === g ? "on" : ""}"><button type="button" data-g="${i}" aria-pressed="${i === g}" aria-label="Use ${esc(x.name)}"><span class="nbswatch" style="background:${x.colour}"></span></button>
      <input type="text" value="${esc(x.name)}" data-gname="${i}" aria-label="Group name"><input type="color" value="${x.colour}" data-gcol="${i}" aria-label="Group colour"></span>`).join("") +
      `<span class="nbgroup ${g === -1 ? "on" : ""}"><button type="button" data-g="-1" aria-pressed="${g === -1}">Clear wells</button></span><button type="button" class="btn small" id="pladdg">+ group</button>`;
  };
  const drawGrid = () => {
    const [R, C] = NB_PLATES[p.format];
    grid.innerHTML = `<table class="nbplate nbplate-${p.format}"><tr><th></th>${Array.from({ length: C }, (_, c) => `<th data-col="${c + 1}">${c + 1}</th>`).join("")}</tr>` +
      Array.from({ length: R }, (_, r) => `<tr><th data-row="${nbRowName(r)}">${nbRowName(r)}</th>${Array.from({ length: C }, (_, c) => {
        const id = `${nbRowName(r)}${c + 1}`, w = p.wells[id], col = w && p.groups[w.g]?.colour;
        return `<td data-well="${id}" title="${id}${w?.label ? `: ${esc(w.label)}` : ""}" style="${col ? `background:${col}` : ""}">${esc(w?.label || "")}</td>`;
      }).join("")}</tr>`).join("") + "</table>";
  };
  const paint = id => {
    if (g === -1) delete p.wells[id];
    else { const base = L.value.trim(); p.wells[id] = { g, label: base ? (A.checked ? `${base} ${counter++}` : base) : "" }; }
    const td = grid.querySelector(`[data-well="${id}"]`), w = p.wells[id];
    td.style.background = w ? p.groups[w.g].colour : ""; td.textContent = w?.label || ""; td.title = id + (w?.label ? `: ${w.label}` : "");
  };
  drawGroups(); drawGrid();
  G.addEventListener("click", ev => {
    const b = ev.target.closest("[data-g]"); if (b) { g = +b.dataset.g; drawGroups(); }
    if (ev.target.id === "pladdg") { p.groups.push({ name: `Group ${p.groups.length + 1}`, colour: "#C9B3E6" }); g = p.groups.length - 1; drawGroups(); }
  });
  G.addEventListener("input", ev => {
    const n = ev.target.dataset.gname, c = ev.target.dataset.gcol;
    if (n !== undefined) p.groups[+n].name = ev.target.value;
    if (c !== undefined) { p.groups[+c].colour = ev.target.value; ev.target.parentElement.querySelector(".nbswatch").style.background = ev.target.value; drawGrid(); }
  });
  L.oninput = () => { counter = 1; };
  F.onchange = () => {
    // Intent: changing the plate size keeps the wells that still exist on the new plate.
    p.format = +F.value; const [R, C] = NB_PLATES[p.format];
    Object.keys(p.wells).forEach(id => { if (id.charCodeAt(0) - 65 >= R || +id.slice(1) > C) delete p.wells[id]; });
    drawGrid();
  };
  // Intent: pointer events, so wells can be tapped or dragged across with a finger or pen as well as a mouse.
  let last = "";
  grid.addEventListener("pointerdown", ev => {
    const td = ev.target.closest("[data-well]"), row = ev.target.closest("[data-row]"), col = ev.target.closest("[data-col]");
    const [R, C] = NB_PLATES[p.format];
    if (td) { painting = true; last = td.dataset.well; paint(last); ev.preventDefault(); }
    if (row) for (let c = 1; c <= C; c++) paint(`${row.dataset.row}${c}`);
    if (col) for (let r = 0; r < R; r++) paint(`${nbRowName(r)}${col.dataset.col}`);
  });
  grid.addEventListener("pointermove", ev => {
    if (!painting) return;
    const td = document.elementFromPoint(ev.clientX, ev.clientY)?.closest("[data-well]");
    if (td && td.dataset.well !== last && grid.contains(td)) { last = td.dataset.well; paint(last); }
  });
  const stop = () => { painting = false; last = ""; };
  document.addEventListener("pointerup", stop); document.addEventListener("pointercancel", stop);
  const v = await m;
  document.removeEventListener("pointerup", stop); document.removeEventListener("pointercancel", stop);
  if (v === "" || v === null) return v;
  p.title = T.value.trim();
  return nbPlateHtml(p);
}

// ------------------------------------------------------------------ protocols in entries
async function nbProtocolDialog(selfPath) {
  const list = (await nbGet("/api/notebook/protocols")).protocols.filter(x => x.path !== selfPath);
  if (!list.length) {
    await modal("Add a protocol", `<p>No protocols yet. Open a project and choose <b>New protocol</b> to write one; then it can be added to any entry.</p>`, [{ text: "OK", value: true, primary: true }]);
    return null;
  }
  const m = modal("Add a protocol", `<p class="small">The entry links to the protocol and keeps a copy of it as it is now, so later changes to the protocol don't change this entry.</p>
    <label class="field"><span>Protocol</span><select id="nbproto">${list.map(x => `<option value="${esc(x.path)}">${esc(x.title)} · v${x.version} · ${esc(x.path.split("/").slice(0, -1).join(" › "))}</option>`).join("")}</select></label>`,
    [{ text: "Cancel", value: false }, { text: "Add", value: true, primary: true }]);
  const s = $("#nbproto");
  if (!(await m)) return null;
  return (await nbGet(`/api/notebook/protocol-block?path=${encodeURIComponent(s.value)}`)).html;
}

// ------------------------------------------------------------------ running a protocol at the bench
// Intent: the protocol itself is never changed. Run this protocol opens a working copy: tick boxes and numbered steps
// can be ticked (with the time), blanks ("____") and table cells can be filled in, and there is room for notes.
// The copy is kept on this device as you go (a reload or a flat battery loses nothing), and Save to lab book files
// it as a dated entry that links to the protocol version used, with what was ticked, filled in and noted.
const nbRunKey = path => `everyome-run:${path}`;
function nbRunDraft(path) { try { return JSON.parse(localStorage.getItem(nbRunKey(path)) || "null"); } catch { return null; } }
const nbClock = iso => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); };
const nbDay = iso => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });

// The protocol's text made ready for a run: steps tickable, blanks as boxes, table cells editable.
function nbRunPrepare(html) {
  const d = document.createElement("div"); d.innerHTML = html;
  d.querySelectorAll("[contenteditable]").forEach(x => x.removeAttribute("contenteditable"));
  d.querySelectorAll(".nbonly").forEach(x => x.remove());
  d.querySelectorAll("ul.nb-check > li").forEach(li => { li.dataset.checked = "false"; });
  d.querySelectorAll("ol").forEach(ol => {
    let n = +(ol.getAttribute("start") || 1);
    ol.querySelectorAll(":scope > li").forEach(li => { li.classList.add("nb-step"); li.dataset.checked = "false"; li.dataset.n = n++; });
  });
  // Intent: "____" in a protocol marks something to write down at the bench (a concentration, a lot number).
  const walk = document.createTreeWalker(d, NodeFilter.SHOW_TEXT);
  const hits = []; while (walk.nextNode()) if (/_{3,}/.test(walk.currentNode.nodeValue)) hits.push(walk.currentNode);
  hits.forEach(t => {
    const frag = document.createDocumentFragment();
    t.nodeValue.split(/(_{3,})/).forEach((part, i) => {
      if (i % 2) { const inp = document.createElement("input"); inp.type = "text"; inp.className = "nbblank"; inp.setAttribute("aria-label", "Fill in"); frag.appendChild(inp); }
      else if (part) frag.appendChild(document.createTextNode(part));
    });
    t.replaceWith(frag);
  });
  d.querySelectorAll("table:not(.nb-plate-grid) td").forEach(td => { if (!td.closest("figure.nb-plate")) td.contentEditable = "true"; });
  return d.innerHTML;
}
const nbTickable = li => li && (li.classList.contains("nb-step") || li.parentElement?.matches("ul.nb-check"));

// ------------------------------------------------------------------ timers in a run
// Intent: a step that says how long something takes ("incubate 30 min at 37 °C", "spin 1 h 30 min") gets a timer
// button. A timer is written into the step (when it ran), so the saved run records the timings. Timers live in the
// run kept on this device, so they carry on through a reload or another page. In the apps they are also handed to
// the system: on iPhone and iPad a Live Activity (Dynamic Island, Lock Screen) and an alarm that rings when the phone
// is locked or silenced (AlarmKit, iOS 26 and later; a notification before that); on the Mac a notification.
const NB_UNIT = { s: 1, sec: 1, secs: 1, second: 1, seconds: 1, min: 60, mins: 60, minute: 60, minutes: 60, h: 3600, hr: 3600, hrs: 3600, hour: 3600, hours: 3600 };
// Units are lower case on purpose: "70S ribosomes" and "1 H2O" are not times. A range ("5–10 min") gives its first number.
const NB_DUR = /(\d+(?:[.,]\d+)?)(?:\s*(?:–|—|-|to)\s*\d+(?:[.,]\d+)?)?\s*(seconds?|secs?|s|minutes?|mins?|min|hours?|hrs?|hr|h)(?![A-Za-zµ\d])/g;
function nbDurations(text) {
  const hits = [...String(text).matchAll(NB_DUR)].map(m => ({ at: m.index, to: m.index + m[0].length, secs: parseFloat(m[1].replace(",", ".")) * NB_UNIT[m[2]], unit: NB_UNIT[m[2]] }));
  const out = [];
  hits.forEach(h => {
    const last = out[out.length - 1];
    // Intent: "1 h 30 min" is one time, not two.
    if (last && last.unit > h.unit && /^\s*(and\s*)?$/.test(text.slice(last.to, h.at))) { last.secs += h.secs; last.to = h.to; last.unit = h.unit; }
    else out.push({ ...h });
  });
  const seen = new Set();
  return out.map(h => Math.round(h.secs)).filter(s => s >= 1 && s <= 72 * 3600 && !seen.has(s) && seen.add(s)).slice(0, 3);
}
function nbDurText(secs) {
  const h = Math.floor(secs / 3600), m = Math.floor(secs % 3600 / 60), s = Math.round(secs % 60);
  return [h && `${h} h`, m && `${m} min`, s && `${s} s`].filter(Boolean).join(" ") || "0 s";
}
const nbLeft = ms => { const s = Math.max(0, Math.ceil(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
const nbUid = () => { const b = crypto.getRandomValues(new Uint8Array(16)); b[6] = b[6] & 15 | 64; b[8] = b[8] & 63 | 128;
  const h = [...b].map(x => x.toString(16).padStart(2, "0")).join(""); return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`; };

// A step's own words (not its sub-steps, times or buttons).
function nbStepText(li) {
  const c = li.cloneNode(true);
  c.querySelectorAll("ul,ol,.nb-time,.nb-timer,.nbtimer-go").forEach(x => x.remove());
  c.querySelectorAll("input.nbblank").forEach(i => i.replaceWith(i.value || "…"));
  return c.textContent.replace(/\s+/g, " ").trim();
}
// What the Lock Screen and Dynamic Island show for a step: its number and the first few words ("18. Wash").
// A step that starts in bold ("<b>Wash</b> twice in PBS") is named by the bold words.
function nbStepLabel(li) {
  const lead = li.firstElementChild, txt = nbStepText(li);
  let name = lead && /^(B|STRONG)$/.test(lead.tagName) && txt.startsWith(lead.textContent.trim()) ? lead.textContent.trim() : txt.split(/[,.;:(]| – | - /)[0].trim();
  if (name.length > 28) name = name.slice(0, 28).replace(/\s+\S*$/, "") + "…";
  return (li.dataset.n ? `${li.dataset.n}. ` : "") + (name || "Step");
}

// Sound and system alerts in the page (the apps' own alarms ring even when the page isn't showing).
let NB_AUDIO = null;
function nbChime() {
  try {
    NB_AUDIO = NB_AUDIO || new (window.AudioContext || window.webkitAudioContext)();
    const a = NB_AUDIO, t0 = a.currentTime;
    for (let i = 0; i < 6; i++) {
      const o = a.createOscillator(), g = a.createGain();
      o.frequency.value = i % 2 ? 660 : 880; o.connect(g); g.connect(a.destination);
      const t = t0 + i * 0.35; g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.3, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.3);
      o.start(t); o.stop(t + 0.32);
    }
  } catch { /* no sound here */ }
}
const nbNativeHandler = () => window.webkit?.messageHandlers?.everyome || window.webkit?.messageHandlers?.everyomeRun || null;
// Intent: tell the app (iPhone, iPad or Mac) what the run looks like now; it keeps the Live Activity, widgets and
// alarms in step. The same message again changes nothing, so it is sent only when something changed.
const NB_SENT = {};
function nbNative(path, state) {
  const h = nbNativeHandler(); if (!h) return;
  const msg = { kind: "run", run: path, ...state }, key = JSON.stringify(msg);
  if (NB_SENT[path] === key) return;
  NB_SENT[path] = key;
  try { const p = h.postMessage(msg); p && p.catch && p.catch(() => {}); } catch { /* not inside an app */ }
}
// The run as the app shows it: the protocol, the step being worked on, and the timers still to go.
function nbRunState(d, sheet) {
  const all = [...sheet.querySelectorAll("li")].filter(nbTickable), n = all.filter(li => li.dataset.checked === "true").length;
  const next = all.find(li => li.dataset.checked !== "true");
  return { action: "update", title: d.title || "", step: next ? nbStepLabel(next) : all.length ? "All steps ticked" : "",
    progress: all.length ? `${n} of ${all.length}` : "", started: Date.parse(d.started) || Date.now(),
    timers: (d.timers || []).filter(t => !t.done).map(t => ({ id: t.id, label: t.label, what: nbDurText(t.secs), start: t.start, end: t.end })) };
}
function nbAlert(t, title) {
  // Intent: a timer that rang while Everyome was closed was already announced by the system; only note it.
  if (Date.now() - t.end > 60000) return;
  nbChime();
  toast(`Time's up: ${t.label} (${nbDurText(t.secs)})`, true);
  if (!nbNativeHandler() && window.Notification?.permission === "granted" && document.hidden) {
    try { new Notification(`Time's up: ${t.label}`, { body: `${nbDurText(t.secs)} timer · ${title || "Everyome"}`, tag: t.id }); } catch { /* ignore */ }
  }
}
// The note in the step: "⏱︎ 30 min from 10:02", then "⏱︎ 30 min, 10:02–10:32" when it rings.
function nbTimerNote(t) {
  const from = nbClock(new Date(t.start).toISOString()), to = nbClock(new Date(t.stopped || t.end).toISOString());
  return t.stopped ? `⏱︎ ${nbDurText(t.secs)} from ${from}, stopped at ${to}` : t.done ? `⏱︎ ${nbDurText(t.secs)}, ${from}–${to}` : `⏱︎ ${nbDurText(t.secs)} from ${from}`;
}
// Intent: a timer can ring while its run isn't on screen; the run kept on the device is changed instead.
function nbFinishStored(path, ids) {
  const d = nbRunDraft(path); if (!d) return;
  const box = document.createElement("div"); box.innerHTML = d.sheet;
  (d.timers || []).forEach(t => { if (ids.includes(t.id)) { t.done = true; const sp = box.querySelector(`.nb-timer[data-timer="${t.id}"]`); if (sp) sp.textContent = nbTimerNote(t); } });
  d.sheet = box.innerHTML;
  try { localStorage.setItem(nbRunKey(path), JSON.stringify(d)); } catch { /* storage full: the alert still showed */ }
  nbNative(path, nbRunState(d, box));
}
function nbTimersTick() {
  const now = Date.now();
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i); if (!key?.startsWith("everyome-run:")) continue;
    const path = key.slice(13), d = nbRunDraft(path), due = (d?.timers || []).filter(t => !t.done && t.end <= now);
    if (!due.length) continue;
    if (NB.runLive?.path === path) NB.runLive.ring(due.map(t => t.id));
    else { due.forEach(t => nbAlert(t, d.title)); nbFinishStored(path, due.map(t => t.id)); }
  }
  NB.runLive?.draw();
}
setInterval(nbTimersTick, 1000);
// Intent: when the app opens again, it hears about runs that still have timers going (a Live Activity may need them).
setTimeout(() => {
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i); if (!key?.startsWith("everyome-run:")) continue;
    const path = key.slice(13), d = nbRunDraft(path);
    if ((d?.timers || []).some(t => !t.done)) { const box = document.createElement("div"); box.innerHTML = d.sheet; nbNative(path, nbRunState(d, box)); }
  }
}, 500);

async function nbRun(el) {
  const path = NB.run, key = nbRunKey(path);
  const b = await nbGet(`/api/notebook/protocol-block?path=${encodeURIComponent(path)}`);
  const snap = document.createElement("div"); snap.innerHTML = b.html;
  let d = nbRunDraft(path);
  if (!d) d = { started: new Date().toISOString(), version: b.version, sheet: nbRunPrepare(snap.querySelector(".nb-snap")?.innerHTML || ""), notes: "",
    folder: path.split("/").slice(0, -1).join("/") };
  d.title = b.title; d.timers = d.timers || [];
  const opts = nbFolderOptions(NB.tree || []);
  el.innerHTML = `<div class="kicker"><span class="medal" aria-hidden="true">✎</span><span class="label">Running a protocol</span></div>
    <h1>${esc(b.title)}</h1>
    <p class="small muted">Version ${esc(d.version)} · started ${esc(nbDay(d.started))}, ${esc(nbClock(d.started))}${d.version !== b.version ? ` · <b>the protocol has changed since this run started</b> (now version ${esc(b.version)}); this run keeps the version it began with` : ""}</p>
    <p class="small nbnoprint">Tap a step to tick it. Fill in the boxes and table cells as you go. Steps that give a time have a ⏱︎ button that starts a timer for it. Your progress stays on this device until you save it to the lab book.</p>
    <div class="nbsheet"><div class="nbdoc nbrun" id="runsheet"></div></div>
    <h2>Notes</h2><textarea class="runnotes" id="runnotes" placeholder="Anything that changed or went wrong: lot numbers, timings, observations"></textarea>
    <label class="field" style="margin-top:12px;max-width:520px"><span>File the run in</span><select id="runfolder">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === d.folder ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
    <div class="runbar" id="runbar"><div class="runtimers" id="runtimers" aria-live="polite"></div><span class="prog" id="runprog"></span>
      <button class="btn" id="runtimer" title="A timer for the step you're on">⏱︎ Timer…</button><button class="btn" id="runleave"><span class="wide">Leave for now</span><span class="narrow">Leave</span></button><button class="btn" id="runreset"><span class="wide">Start again</span><span class="narrow">Restart</span></button>
      <button class="btn primary" id="runsave"><span class="wide">Save to lab book</span><span class="narrow">Save</span></button></div><div class="runspace" id="runspace"></div>`;
  const sheet = $("#runsheet", el), notes = $("#runnotes", el), folderSel = $("#runfolder", el);
  // Intent: on phones the bar is fixed to the bottom of the screen; keep the page's end clear of it as it grows with timers.
  const bar = $("#runbar", el), space = $("#runspace", el);
  if (window.ResizeObserver) new ResizeObserver(() => space.style.setProperty("--runbar-h", (bar.offsetHeight + 8) + "px")).observe(bar);
  sheet.innerHTML = d.sheet; notes.value = d.notes || "";
  nbFix(sheet, path);
  const steps = () => [...sheet.querySelectorAll("li")].filter(nbTickable);
  // Intent: the ⏱︎ buttons are drawn each time and never kept in the run or the saved entry.
  // Intent: numbered steps and tick boxes, and plain paragraphs too (many protocols are written as paragraphs).
  [...steps(), ...[...sheet.querySelectorAll("p")].filter(p => !p.closest("li,td,th,figure,details"))].forEach(li => {
    const secs = nbDurations(nbStepText(li)); if (!secs.length) return;
    const box = document.createElement("span"); box.className = "nbtimer-go nbnoprint";
    box.innerHTML = secs.map(x => `<button type="button" class="btn small" data-secs="${x}" title="Start a ${esc(nbDurText(x))} timer">⏱︎ ${esc(nbDurText(x))}</button>`).join("");
    const sub = li.querySelector(":scope > ul, :scope > ol"); sub ? sub.before(box) : li.appendChild(box);
  });
  const sheetHtml = () => { const c = sheet.cloneNode(true); c.querySelectorAll(".nbtimer-go").forEach(x => x.remove()); return c.innerHTML; };
  const note = (li, t) => {
    let sp = sheet.querySelector(`.nb-timer[data-timer="${t.id}"]`);
    if (!sp && li) { sp = document.createElement("span"); sp.className = "nb-timer"; sp.dataset.timer = t.id;
      const at = li.querySelector(":scope > .nbtimer-go") || li.querySelector(":scope > ul, :scope > ol"); at ? at.before(sp) : li.appendChild(sp); }
    if (sp) sp.textContent = nbTimerNote(t);
  };
  const timersBox = $("#runtimers", el);
  const draw = () => {
    if (!timersBox.isConnected) return;
    const now = Date.now(), shown = d.timers.filter(t => !t.done || !t.seen);
    timersBox.innerHTML = shown.map(t => `<span class="runtimer ${t.done ? "rang" : ""}" data-t="${esc(t.id)}"><b>${esc(t.label)}</b>
      <span class="left">${t.done ? "Time's up" : nbLeft(t.end - now)}</span>
      <button type="button" class="btn small" data-tact="more">+1 min</button><button type="button" class="btn small" data-tact="${t.done ? "seen" : "stop"}">${t.done ? "OK" : "Stop"}</button></span>`).join("");
  };
  const startTimer = (li, secs) => {
    if (!nbNativeHandler() && window.Notification?.permission === "default") Notification.requestPermission().catch(() => {});
    try { NB_AUDIO = NB_AUDIO || new (window.AudioContext || window.webkitAudioContext)(); NB_AUDIO.resume(); } catch { /* no sound here */ }  // a tap lets the page make sound later
    const t = { id: nbUid(), label: li ? nbStepLabel(li) : "Timer", secs, start: Date.now(), end: Date.now() + secs * 1000, done: false };
    d.timers.push(t); note(li, t); keep(); draw();
    toast(`${nbDurText(secs)} timer started for ${t.label}.`, true);
  };
  const progress = () => { const all = steps(), n = all.filter(li => li.dataset.checked === "true").length;
    $("#runprog", el).textContent = all.length ? `${n} of ${all.length} steps ticked` : "No tick boxes in this protocol"; };
  const keep = () => {
    sheet.querySelectorAll("input.nbblank").forEach(i => i.setAttribute("value", i.value));
    d.sheet = sheetHtml(); d.notes = notes.value; d.folder = folderSel.value;
    try { localStorage.setItem(key, JSON.stringify(d)); } catch { toast("This device's storage is full, so the run isn't being kept as you go. Save it to the lab book soon."); }
    progress();
    nbNative(path, nbRunState(d, sheet));
  };
  NB.runLive = { path, draw, ring: ids => {
    d.timers.forEach(t => { if (ids.includes(t.id) && !t.done) { t.done = true; note(null, t); nbAlert(t, d.title); } });
    keep(); draw();
  } };
  timersBox.addEventListener("click", ev => {
    const btn = ev.target.closest("[data-tact]"), t = btn && d.timers.find(x => x.id === btn.closest("[data-t]").dataset.t); if (!t) return;
    if (btn.dataset.tact === "more") { t.end = Math.max(t.end, Date.now()) + 60000; t.done = false; t.seen = false; }
    else if (btn.dataset.tact === "stop") { t.done = true; t.seen = true; t.stopped = Date.now(); }
    else t.seen = true;
    note(null, t); keep(); draw();
  });
  $("#runtimer", el).onclick = () => {
    const ans = prompt("A timer for how long? For example 10 min, 90 s or 1 h 30 min.", "5 min"); if (ans == null) return;
    const secs = nbDurations(/^\s*\d+(?:[.,]\d+)?\s*$/.test(ans) ? `${ans} min` : ans)[0];
    if (!secs) { toast("That isn't a time Everyome can read. Try 10 min, 90 s or 1 h 30 min."); return; }
    startTimer(steps().find(li => li.dataset.checked !== "true") || null, secs);
  };
  sheet.addEventListener("click", ev => {
    const go = ev.target.closest(".nbtimer-go button");
    if (go) { startTimer(go.closest("li,p"), +go.dataset.secs); return; }
    if (ev.target.closest("input,a,td,button,summary,figure")) return;
    const li = ev.target.closest("li"); if (!nbTickable(li) || !sheet.contains(li)) return;
    const on = li.dataset.checked !== "true";
    li.dataset.checked = on ? "true" : "false";
    li.querySelector(":scope > .nb-time")?.remove();
    if (on) {
      const t = document.createElement("span"); t.className = "nb-time"; t.textContent = nbClock(new Date().toISOString());
      const sub = li.querySelector(":scope > ul, :scope > ol"); sub ? sub.before(t) : li.appendChild(t);
    }
    keep();
  });
  sheet.addEventListener("input", keep); notes.addEventListener("input", keep); folderSel.addEventListener("change", keep);
  keep(); draw();
  const back = () => { NB.run = null; NB.entry = path; NB.edit = false; go("notebook"); };
  const running = () => d.timers.some(t => !t.done);
  $("#runleave", el).onclick = () => { keep(); NB.runLive = null; if (!running()) nbNative(path, { action: "end" }); toast("Kept on this device. Open the protocol and choose Carry on with the run.", true); back(); };
  $("#runreset", el).onclick = () => { if (!confirm("Start again? The ticks, filled-in boxes and notes of this run are cleared.")) return; localStorage.removeItem(key); NB.runLive = null; nbNative(path, { action: "end" }); go("notebook"); };
  $("#runsave", el).onclick = ev => guarded(ev.currentTarget, async () => {
    keep();
    const done = sheet.cloneNode(true);
    done.querySelectorAll(".nbtimer-go").forEach(x => x.remove());
    done.querySelectorAll("input.nbblank").forEach(i => { const sp = document.createElement("span"); sp.className = "nb-filled"; sp.textContent = i.value.trim() || "____"; i.replaceWith(sp); });
    done.querySelectorAll("[contenteditable]").forEach(x => x.removeAttribute("contenteditable"));
    done.querySelectorAll("[data-src]").forEach(x => { x.setAttribute(x.tagName === "IMG" ? "src" : "href", x.dataset.src); x.removeAttribute("data-src"); });
    done.querySelectorAll("a").forEach(a => { a.removeAttribute("target"); a.removeAttribute("rel"); });
    const all = [...done.querySelectorAll("li")].filter(nbTickable), ticked = all.filter(li => li.dataset.checked === "true");
    const short = li => { const c = li.cloneNode(true); c.querySelectorAll("ul,ol,.nb-time").forEach(x => x.remove()); const t = c.textContent.replace(/\s+/g, " ").trim(); return t.length > 70 ? t.slice(0, 68) + "…" : t; };
    const missed = all.filter(li => li.dataset.checked !== "true");
    const a = x => esc(String(x));
    const notesHtml = notes.value.trim() ? notes.value.trim().split(/\n\s*\n/).map(p => `<p>${esc(p).replace(/\n/g, "<br>")}</p>`).join("") : "<p>No notes.</p>";
    const html = `<p><b>Protocol:</b> ${esc(b.title)} · version ${a(d.version)}<br><b>Started:</b> ${esc(nbDay(d.started))}, ${esc(nbClock(d.started))} · <b>Saved:</b> ${esc(nbClock(new Date().toISOString()))}`
      + (all.length ? `<br><b>Steps ticked:</b> ${ticked.length} of ${all.length}</p>` : "</p>")
      + (missed.length ? `<p><b>Not ticked:</b></p><ul>${missed.map(li => `<li>${li.dataset.n ? `Step ${a(li.dataset.n)}: ` : ""}${esc(short(li))}</li>`).join("")}</ul>` : "")
      + `<h2>Notes</h2>${notesHtml}`
      + `<details class="nb-protocol" open data-protocol-id="${a(b.id)}" data-protocol="${a(b.path)}" data-version="${a(d.version)}" data-title="${a(b.title)}">`
      + `<summary>Protocol as run: ${esc(b.title)} · version ${a(d.version)}</summary><div class="nb-snap">${done.innerHTML}</div></details>`;
    const r = await nbPost("/api/notebook/entry", { folder: folderSel.value, type: "entry", title: `${b.title} (run)`, tags: ["protocol run"], html });
    localStorage.removeItem(key);
    NB.runLive = null; nbNative(path, { action: "end" });
    NB.run = null; NB.entry = r.path; NB.folder = folderSel.value; NB.edit = false;
    go("notebook"); toast("Saved to the lab book, dated today.", true);
  });
}

// Intent: entries listed elsewhere (the Home page) open in the lab book.
document.addEventListener("click", e => {
  const b = e.target.closest("[data-nbopen]");
  if (b && nbLeaveOk()) { NB.book = b.dataset.nbbook || ""; NB.entry = b.dataset.nbopen; NB.edit = false; NB.run = null; NB.kind = ""; NB.q = ""; NB.folder = NB.entry.split("/").slice(0, -1).join("/"); nbOpenParents(NB.folder); go("notebook"); }
});

window.Everyome.notebook = { md: nbMd, copyForBenchling, copy: nbCopy, addRun: nbAddRun };

// Intent: the apps' widgets and Live Activity open a page: the lab book, Bench tools, or the run in progress
// (the one with the soonest timer, else the one changed last).
window.Everyome.openFromApp = page => {
  if (!window.Everyome.started) { window.Everyome.startPage = () => window.Everyome.openFromApp(page); return; }
  if (page === "tools") return go("tools");
  if (page === "run") {
    let best = null;
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i); if (!key?.startsWith("everyome-run:")) continue;
      const d = nbRunDraft(key.slice(13)); if (!d) continue;
      const next = Math.min(...(d.timers || []).filter(t => !t.done).map(t => t.end), Infinity);
      if (!best || next < best.next || (next === best.next && d.started > best.started)) best = { path: key.slice(13), next, started: d.started };
    }
    if (best && nbLeaveOk()) { NB.run = best.path; NB.entry = best.path; NB.edit = false; return go("notebook"); }
  }
  if (nbLeaveOk()) go("notebook");
};
