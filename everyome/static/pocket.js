/* Everyome Pocket: the phone and iPad version of Everyome (lab book, manuals, the analysis picker; no analyses).
   Loaded before app.js. It answers the same /api/... calls the computer's server answers, from this device's own
   storage (IndexedDB), so app.js and notebook.js run unchanged and everything works offline. When the device is on the
   same network as the computer it was paired with, sync() swaps changes both ways (core/pocket.py, /api/sync/...).

   Stored here: docs (one per lab book file: id, path, details, HTML, the hash of the computer's copy it was last in
   step with, and whether it has changes not sent yet), folders, attachments (as blobs), earlier versions made here, an
   outbox of notes added to daily logs, the Bin (files deleted here, until restored or deleted for good), deletions
   not yet sent to the computer, and small settings (the device token, the catalogue). Shared lab books (a lab drive
   set up on the computer) are kept as a view-only copy from the last sync, in their own store; nothing here changes
   them, but anything in them can be copied into this device's own lab book. */
"use strict";
window.EVERYOME_POCKET = true;
document.body.classList.add("pocket");

window.EveryomePocket = (() => {
  // ------------------------------------------------------------------ storage
  const DB_NAME = "everyome-pocket";
  let dbp = null;
  const idb = () => dbp || (dbp = new Promise((ok, bad) => {
    const r = indexedDB.open(DB_NAME, 3);
    r.onupgradeneeded = ev => {
      const d = r.result;
      if (ev.oldVersion < 1) {
        d.createObjectStore("docs", { keyPath: "id" });
        d.createObjectStore("hist", { keyPath: "key" }).createIndex("doc", "doc");
        d.createObjectStore("files", { keyPath: "key" });
        d.createObjectStore("folders", { keyPath: "path" });
        d.createObjectStore("outbox", { keyPath: "n", autoIncrement: true });
        d.createObjectStore("kv", { keyPath: "k" });
      }
      // Intent: version 2 adds the Bin and the deletions waiting to be sent; everything already here is kept.
      if (ev.oldVersion < 2) {
        d.createObjectStore("bin", { keyPath: "key" });
        d.createObjectStore("gone", { keyPath: "id" });
      }
      // Intent: version 3 adds the view-only copies of shared lab books (key "<book>/<id>").
      if (ev.oldVersion < 3) d.createObjectStore("shared", { keyPath: "key" }).createIndex("book", "book");
    };
    // Intent: another copy of the app (an old tab) lets go when this one needs to upgrade or clear the storage.
    r.onsuccess = () => { r.result.onversionchange = () => { r.result.close(); dbp = null; }; ok(r.result); };
    r.onerror = () => bad(r.error);
    r.onblocked = () => window.toast?.("Close Everyome in your other tabs or windows, then reopen it.");
  }));
  const req = r => new Promise((ok, bad) => { r.onsuccess = () => ok(r.result); r.onerror = () => bad(r.error); });
  const store = async (name, mode = "readonly") => (await idb()).transaction(name, mode).objectStore(name);
  const all = async name => req((await store(name)).getAll());
  const get = async (name, key) => req((await store(name)).get(key));
  const put = async (name, v) => req((await store(name, "readwrite")).put(v));
  const del = async (name, key) => req((await store(name, "readwrite")).delete(key));
  const kvGet = async (k, d = null) => (await get("kv", k))?.v ?? d;
  const kvSet = (k, v) => put("kv", { k, v });

  // Intent: the whole lab book's text is small, so it is kept in memory and written through; attachments stay on disk.
  const L = { docs: new Map(), folders: new Set(), ready: null };
  // Shared lab books, view only: id → { name, synced, unreachable, folders: Set, docs: Map }.
  const SH = new Map();
  const shBook = (id, name = id) => SH.get(id) || (SH.set(id, { name, synced: "", unreachable: false, folders: new Set(), docs: new Map() }), SH.get(id));
  const load = () => L.ready || (L.ready = (async () => {
    (await all("docs")).forEach(d => L.docs.set(d.id, d));
    (await all("folders")).forEach(f => L.folders.add(f.path));
    for (const b of await kvGet("sharedBooks", [])) Object.assign(shBook(b.id, b.name), { synced: b.synced || "", unreachable: !!b.unreachable, folders: new Set(b.folders || []) });
    for (const d of await all("shared")) if (SH.has(d.book)) SH.get(d.book).docs.set(d.id, d);
    // Intent: ask the phone not to clear this storage when space runs low (Safari may still ask the user).
    try { await navigator.storage?.persist?.(); } catch { /* not offered */ }
  })());
  const saveDoc = d => { L.docs.set(d.id, d); changed(); return put("docs", d); };
  // Intent: the read functions below work on V: this device's lab book (L), or for a moment a shared lab book's
  // view-only copy, so the two are read by the same rules.
  let V = L;
  const at = (src, fn) => { const o = V; V = src; try { return fn(); } finally { V = o; } };

  // ------------------------------------------------------------------ small helpers (app.js is not loaded yet)
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const pad = n => String(n).padStart(2, "0");
  const day = (t = new Date()) => `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
  const now = (t = new Date()) => `${day(t)} ${pad(t.getHours())}:${pad(t.getMinutes())}`;
  const rid = () => [...crypto.getRandomValues(new Uint8Array(6))].map(b => b.toString(16).padStart(2, "0")).join("");
  const fail = msg => { throw new Error(msg); };
  const deviceKind = () => /iPad|Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1 ? "iPad" : /iPhone/.test(navigator.userAgent) ? "iPhone" : /Android/.test(navigator.userAgent) ? "Android phone" : "this device";
  const parse = html => new DOMParser().parseFromString(`<body>${html || ""}</body>`, "text/html").body;
  // Intent: like richtext.to_text on the computer, a space between blocks, so "16 December 2026" and "13:52" don't run together.
  const text = html => parse(String(html || "").replace(/<\/(p|div|h[1-6]|li|tr|td|th|section|header|footer|blockquote|pre|figcaption)>|<br\s*\/?>/gi, "$& "))
    .textContent.replace(/\s+/g, " ").trim();

  // Intent: the computer cleans every file again when it arrives (core/richtext.py); this keeps the phone's own copy
  // free of anything that could run.
  function clean(html) {
    const b = parse(html);
    b.querySelectorAll("script,style,iframe,object,embed,link,meta,base,form,input,button,textarea,select").forEach(n => n.remove());
    b.querySelectorAll("*").forEach(n => [...n.attributes].forEach(a => {
      const v = a.value.trim().toLowerCase();
      if (a.name.startsWith("on") || (["href", "src", "xlink:href", "action"].includes(a.name) && /^(javascript|vbscript|data:text)/.test(v))) n.removeAttribute(a.name);
    }));
    return b.innerHTML;
  }

  // Same rules as core/notebook.py.
  const ENTRY_RE = /^(?:\d{4}-\d{2}-\d{2}_[A-Za-z0-9._-]+|daily-log)\.(?:md|html)$/;
  const LOG = "daily-log.html";
  function cleanPart(name) {
    const n = String(name || "").trim().replace(/[^A-Za-z0-9 _.()-]+/g, "-").replace(/^[ .-]+|[ .-]+$/g, "");
    if (!n || n.startsWith(".")) fail("Give a name with letters or numbers.");
    return n.slice(0, 80);
  }
  const slug = t => (String(t).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "entry").slice(0, 60);
  const parent = p => p.split("/").slice(0, -1).join("/");
  const fname = p => p.split("/").pop();
  const stem = p => fname(p).replace(/\.(md|html)$/, "");
  const byPath = p => [...V.docs.values()].find(d => d.path === p) || fail(`No entry at ${p}.`);
  const kindOf = d => ["entry", "protocol", "log"].includes(d.meta.type) ? d.meta.type : fname(d.path).startsWith("daily-log") ? "log" : "entry";

  function summary(d) {
    const kind = kindOf(d), m = d.meta;
    return { path: d.path, type: kind, title: String(m.title || stem(d.path).slice(11)),
      date: kind !== "log" ? fname(d.path).slice(0, 10) : String(m.modified || m.created || "").slice(0, 10),
      modified: String(m.modified || ""), author: String(m.author || ""), tags: (m.tags || []).map(String), source: String(m.source || ""),
      version: +m.version || 1, preview: text(d.html).slice(0, 160), unsent: !!d.dirty };
  }
  const newest = (a, b) => (b.date + b.modified + b.path).localeCompare(a.date + a.modified + a.path);

  function protocolRefs(html) {
    const out = [];
    parse(html).querySelectorAll("details.nb-protocol").forEach(n => {
      const id = n.dataset.protocolId;
      if (id && !out.some(r => r.id === id))
        out.push({ id, path: n.dataset.protocol || "", version: /^\d+$/.test(n.dataset.version || "") ? +n.dataset.version : 0, title: n.dataset.title || "" });
    });
    return out;
  }

  // ------------------------------------------------------------------ the lab book, as notebook.py does it
  function tree() {
    const paths = new Set(V.folders);
    V.docs.forEach(d => { let p = parent(d.path); while (p) { paths.add(p); p = parent(p); } });
    const kids = at => [...paths].filter(p => parent(p) === at).sort((a, b) => fname(a).toLowerCase().localeCompare(fname(b).toLowerCase()))
      .map(p => ({ name: fname(p), path: p, entries: [...V.docs.values()].filter(d => parent(d.path) === p).length, children: kids(p) }));
    return kids("");
  }
  function list(folder, kind) {
    let out = [...V.docs.values()].filter(d => !folder || parent(d.path) === folder).map(summary);
    if (kind) out = out.filter(e => e.type === kind);
    return out.sort(newest);
  }
  function search(q, folder) {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return [...V.docs.values()].filter(d => !folder || d.path.startsWith(folder + "/")).filter(d => {
      const t = [d.meta.title, (d.meta.tags || []).join(" "), text(d.html)].join(" ").toLowerCase();
      return words.every(w => t.includes(w));
    }).map(summary).sort(newest).slice(0, 50);
  }
  function usedIn(id) {
    if (!id) return [];
    return [...V.docs.values()].flatMap(d => (d.meta.protocols || []).filter(r => r.id === id).map(r => ({ ...summary(d), protocol_version: r.version }))).sort(newest);
  }
  function read(path) {
    const d = byPath(path), e = { ...summary(d), meta: d.meta, html: d.html, markdown: text(d.html), id: d.id, created: String(d.meta.created || ""),
      links: d.meta.links || [], protocols: d.meta.protocols || [], attachments: [...(d.files || [])].sort(),
      book: "", shared: false, readonly: "", copied_from: d.meta.copied_from || null };
    if (e.type === "protocol") e.used_in = usedIn(d.id);
    return e;
  }
  async function makeFolder(par, name) {
    const p = [par, cleanPart(name)].filter(Boolean).join("/");
    if (L.folders.has(p) || [...L.docs.values()].some(d => d.path.startsWith(p + "/"))) fail(`${p} already exists.`);
    L.folders.add(p); await put("folders", { path: p, dirty: true }); changed();
    return p;
  }
  function folderOk(folder) {
    folder = String(folder || "").replace(/^\/+|\/+$/g, "");
    if (!folder) fail("Put entries in a project or folder, not at the top of the notebook.");
    for (const part of folder.split("/")) if (cleanPart(part) !== part) fail(`Folder names can use letters, numbers, spaces and - _ . ( ); not '${part}'.`);
    return folder;
  }
  async function keepVersion(d) {
    await put("hist", { key: `${d.id}/${Date.now()}-${rid()}`, doc: d.id, meta: d.meta, html: d.html });
  }
  const who = async () => `${await kvGet("device", deviceKind())}`;

  async function create({ folder, title, html, type = "entry", tags = [] }) {
    title = String(title || "").trim(); if (!title) fail("Give the entry a title.");
    if (!["entry", "protocol"].includes(type)) fail("New files are entries or protocols; each project has one daily log.");
    folder = folderOk(folder);
    const base = `${folder}/${day()}_${slug(title)}`;
    let path = `${base}.html`, n = 1;
    while ([...L.docs.values()].some(d => d.path === path)) path = `${base}-${++n}.html`;
    const body = clean(html), id = rid();
    const d = { id, path, html: body, files: [], base: null, dirty: true,
      meta: { id, type, title, created: now(), modified: now(), author: await who(), tags: tags.map(String), links: [], source: "everyome",
        version: 1, protocols: protocolRefs(body) } };
    await saveDoc(d);
    return read(path);
  }
  async function update({ path, html, title, tags }) {
    const d = byPath(path); await keepVersion(d);
    const body = html != null ? clean(html) : d.html;
    d.meta = { ...d.meta, ...(title && title.trim() ? { title: title.trim() } : {}), ...(tags ? { tags: tags.map(String) } : {}),
      modified: now(), modified_by: await who(), version: (+d.meta.version || 1) + 1, protocols: protocolRefs(body) };
    d.html = body; d.dirty = true; await saveDoc(d);
    return read(path);
  }
  async function move({ path, folder }) {
    const d = byPath(path);
    if (kindOf(d) === "log") fail("A daily log belongs to its project and can't be moved.");
    folder = folderOk(folder);
    const to = `${folder}/${fname(path)}`;
    if ([...L.docs.values()].some(x => x.path === to)) fail(`${to} already exists.`);
    d.path = to; d.dirty = true; await saveDoc(d);
    return read(to);
  }
  // ---- the Bin (as core/notebook.py): deleting is undoable until the Bin is emptied. A bin item holds the files it
  // took (one, or everything in a deleted folder) and the folders, so Restore puts it all back.
  const binDocs = b => b.docs || (b.doc ? [b.doc] : []);
  const dropLogNotes = async project => { for (const o of await all("outbox")) if (o.kind === "log" && o.project === project) await del("outbox", o.n); };
  async function remove({ path }) {
    const d = byPath(path), key = rid();
    await put("bin", { key, docs: [d], folders: [], note: { key, id: d.id, path: d.path, title: String(d.meta.title || stem(d.path).slice(11)), type: kindOf(d),
      deleted: now(), deleted_by: await who() } });
    L.docs.delete(d.id); await del("docs", d.id);
    // Intent: notes added to a deleted log but not sent yet would make it again on the computer; they go with it.
    if (kindOf(d) === "log") await dropLogNotes(d.path.split("/")[0]);
    // Intent: only a file the computer has needs telling; one made here and never sent just goes.
    if (d.base) await put("gone", { id: d.id });
    changed();
    return { key, path: d.path };
  }
  async function removeFolder({ path }) {
    path = folderOk(path);
    const inside = p => p === path || p.startsWith(path + "/");
    const docs = [...L.docs.values()].filter(d => d.path.startsWith(path + "/"));
    const recs = (await all("folders")).filter(f => inside(f.path));
    if (!docs.length && !recs.length && !L.folders.has(path)) fail(`No folder at ${path}.`);
    const key = rid();
    await put("bin", { key, docs, folders: recs.map(f => f.path), note: { key, type: "folder", path, title: fname(path), ids: docs.map(d => d.id),
      entries: docs.length, project: !path.includes("/"), deleted: now(), deleted_by: await who() } });
    for (const d of docs) { L.docs.delete(d.id); await del("docs", d.id); await del("gone", d.id); }
    for (const p of [...L.folders].filter(inside)) { L.folders.delete(p); await del("folders", p); }
    if (!path.includes("/")) await dropLogNotes(path);
    // Intent: the computer bins its copy of the folder too, if it knows it (a file or a folder was synced).
    if (docs.some(d => d.base) || recs.some(f => !f.dirty)) await put("gone", { id: `folder:${path}`, folder: path });
    changed();
    return { key, path };
  }
  async function binList() {
    return (await all("bin")).map(b => {
      const docs = binDocs(b), one = docs[0];
      return b.note.type === "folder"
        ? { ...b.note, key: b.key, date: String(b.note.deleted).slice(0, 10), files: 0, preview: `${docs.length} file${docs.length === 1 ? "" : "s"} inside` }
        : { ...b.note, key: b.key, date: b.note.type === "log" ? String(b.note.deleted).slice(0, 10) : fname(b.note.path).slice(0, 10),
            files: (one?.files || []).length, preview: one ? text(one.html).slice(0, 160) : "" };
    }).sort((a, b) => String(b.deleted).localeCompare(String(a.deleted)));
  }
  // Two daily logs' HTML as one (as notebook.merge_logs): each day once, newest first, a day's notes from a then b.
  function mergeLogs(a, b) {
    const days = new Map(), rest = [];
    for (const html of [a, b]) {
      const root = parse(html);
      root.querySelectorAll("section.nb-day[data-day]").forEach(s => {
        const k = s.dataset.day;
        if (days.has(k)) { s.querySelector("h2")?.remove(); days.get(k).insertAdjacentHTML("beforeend", s.innerHTML); }
        else days.set(k, s);
        s.remove();
      });
      if (root.innerHTML.trim()) rest.push(root.innerHTML.trim());
    }
    return [...days.keys()].sort().reverse().map(k => days.get(k).outerHTML).join("\n") + rest.join("\n");
  }
  async function putBack(d) {
    const dir = parent(d.path), st = stem(d.path);
    if (dir && !L.folders.has(dir)) { L.folders.add(dir); await put("folders", { path: dir, dirty: true }); }
    const here = [...L.docs.values()].find(x => x.path === d.path);
    if (here && kindOf(d) === "log") {
      // Intent: a project that started a new log since keeps it, with the old log's days joined in.
      await keepVersion(here);
      here.html = mergeLogs(here.html, d.html); here.files = [...new Set([...(here.files || []), ...(d.files || [])])];
      here.meta = { ...here.meta, modified: now(), version: (+here.meta.version || 1) + 1 }; here.dirty = true;
      await saveDoc(here); return here.path;
    }
    let path = d.path, n = 1;
    while ([...L.docs.values()].some(x => x.path === path)) path = `${dir}/${st}-${++n}.html`;
    if (path !== d.path) d.html = d.html.split(`${st}_files/`).join(`${stem(path)}_files/`);
    // Intent: sent again as a change, so the computer takes it out of its Bin (or makes it, if it was emptied there).
    d.path = path; d.dirty = true;
    await del("gone", d.id); await saveDoc(d);
    return path;
  }
  async function restore({ key }) {
    const b = await get("bin", key) || fail("That isn't in the Bin any more.");
    const docs = binDocs(b);
    if (docs.some(d => L.docs.has(d.id))) fail("That is already back in the lab book.");
    for (const p of b.folders || []) if (!L.folders.has(p)) { L.folders.add(p); await put("folders", { path: p, dirty: true }); }
    const paths = [];
    for (const d of docs) paths.push(await putBack(d));
    if (b.note.type === "folder") { await del("gone", `folder:${b.note.path}`); if (!L.folders.has(b.note.path)) { L.folders.add(b.note.path); await put("folders", { path: b.note.path, dirty: true }); } }
    await del("bin", key); changed();
    return b.note.type === "folder" ? { type: "folder", path: b.note.path } : read(paths[0]);
  }
  async function purge({ key, all: everything }) {
    const keys = key ? [key] : everything === true ? (await all("bin")).map(b => b.key) : fail("Say which file to delete for good, or ask to empty the Bin.");
    for (const k of keys) {
      const b = await get("bin", k); if (!b) continue;
      await del("bin", k);
      for (const d of binDocs(b)) {
        if (L.docs.has(d.id)) continue;
        for (const h of await req((await store("hist")).index("doc").getAll(d.id))) await del("hist", h.key);
        for (const f of (await all("files")).filter(f => f.doc === d.id)) await del("files", f.key);
      }
    }
    notify();
    return { deleted: keys.length, items: await binList() };
  }
  async function history(path) {
    const d = byPath(path), h = await req((await store("hist")).index("doc").getAll(d.id));
    return h.sort((a, b) => b.key.localeCompare(a.key)).map(x => ({ version: x.key, modified: String(x.meta.modified || ""), title: String(x.meta.title || ""),
      number: +x.meta.version || 1, html: x.html }));
  }
  function protocolBlock(path) {
    const e = read(path); if (e.type !== "protocol") fail("That file isn't a protocol.");
    const inner = parse(e.html); inner.querySelectorAll("details.nb-protocol").forEach(n => n.remove());
    return { id: e.id, path: e.path, title: e.title, version: e.version,
      html: `<details class="nb-protocol" data-protocol-id="${esc(e.id)}" data-protocol="${esc(e.path)}" data-version="${e.version}" data-title="${esc(e.title)}">` +
        `<summary>Protocol: ${esc(e.title)} · version ${e.version} (${esc(e.modified.slice(0, 10) || e.date)})</summary><div class="nb-snap">${inner.innerHTML}</div></details><p></p>` };
  }
  // A note for today's section of the project's daily log. Shown here at once; the note itself is what goes to the
  // computer (outbox), so notes added there and here the same day both end up in its log.
  async function logAdd({ project, html }) {
    const proj = cleanPart(String(project || "").split("/")[0]), path = `${proj}/${LOG}`, t = new Date();
    const body = clean(html);
    if (!text(body) && !body.includes("<img")) fail("Write something to add to the log.");
    const by = await who(), clock = `${pad(t.getHours())}:${pad(t.getMinutes())}`;
    let d = [...L.docs.values()].find(x => x.path === path);
    if (!d) d = { id: rid(), path, html: "", files: [], base: null, dirty: false,
      meta: { type: "log", title: `${proj}: daily log`, created: now(), author: by, tags: [], links: [], source: "everyome", version: 0 } };
    else await keepVersion(d);
    d.meta.id = d.id;
    const b = parse(d.html), note = `<div class="nb-note" data-time="${clock}" data-source="${esc(by)}"><p class="nb-by"><small>${clock} · ${esc(by)}</small></p>${body}</div>`;
    const sec = b.querySelector(`section.nb-day[data-day="${day(t)}"]`);
    if (sec) sec.insertAdjacentHTML("beforeend", note);
    else b.insertAdjacentHTML("afterbegin", `<section class="nb-day" data-day="${day(t)}"><h2>${t.toLocaleDateString("en-GB", { weekday: "long", day: "2-digit", month: "long", year: "numeric" }).replace(",", "")}</h2>${note}</section>\n`);
    d.html = b.innerHTML; d.meta = { ...d.meta, modified: now(), version: (+d.meta.version || 0) + 1 };
    await put("outbox", { kind: "log", project: proj, html: body, when: t.getTime() / 1000 });
    await saveDoc(d);
    return read(path);
  }

  // ------------------------------------------------------------------ attachments
  const urls = new Map();
  async function attach(path, file) {
    const d = byPath(path);
    if (file.size > 50 * 1024 * 1024) fail("Attachments can be up to 50 MB.");
    let name = (file.name || "file").split("/").pop().replace(/[^A-Za-z0-9_.-]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "file";
    if (/^image\.(png|jpe?g)$/i.test(name)) name = `photo-${day()}-${rid().slice(0, 4)}${name.slice(5)}`;  // Intent: camera photos all arrive as image.jpg.
    const dot = name.lastIndexOf("."), base = dot > 0 ? name.slice(0, dot) : name, ext = dot > 0 ? name.slice(dot) : "";
    let n = 1; d.files = d.files || [];
    while (d.files.includes(name)) name = `${base}-${++n}${ext}`;
    await put("files", { key: `${d.id}/${name}`, doc: d.id, name, blob: file, dirty: true });
    d.files.push(name); await saveDoc(d);
    const link = esc(`${stem(d.path)}_files/${name}`), img = /\.(png|jpe?g|gif|svg|webp)$/i.test(name);
    return { name, src: `${stem(d.path)}_files/${name}`, html: img ? `<img src="${link}" alt="${esc(name)}">` : `<a href="${link}">${esc(name)}</a>` };
  }
  async function fileUrl(path, name) {
    const d = byPath(path), key = `${d.id}/${name}`;
    if (urls.has(key)) return urls.get(key);
    const f = await get("files", key);
    if (!f) return null;
    const u = URL.createObjectURL(f.blob); urls.set(key, u); return u;
  }
  // Intent: links to "<entry>_files/<name>" are shown from this device's copy; data-src keeps the file's own link.
  function fixFiles(root, entryPath, book = "") {
    if (!entryPath) return;
    root.querySelectorAll("img[src],a[href]").forEach(n => {
      const attr = n.tagName === "IMG" ? "src" : "href", u = n.dataset.src || n.getAttribute(attr);
      if (!/^[^/:]+_files\/[^/]+$/.test(u)) return;
      n.dataset.src = u;
      if (n.tagName === "IMG") n.removeAttribute("src");
      // Intent: a shared lab book's attachments stay on the lab drive; only its text comes to the phone.
      (book ? Promise.resolve(null) : fileUrl(entryPath, u.split("/").pop())).then(x => {
        if (x) n.setAttribute(attr, x);
        else { n.title = "Kept on the computer only (too large to copy here, or not synced yet)."; if (n.tagName === "IMG") n.alt = `${n.alt || "Image"} (on the computer)`; }
      }).catch(() => {});
    });
  }

  // ------------------------------------------------------------------ the catalogue: suites, picker, manuals
  let CAT = null;
  async function catalogue() {
    if (CAT) return CAT;
    try {
      const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 5000);
      // Intent: in the app this is the copy bundled with it (apple/build_web.py); in a browser, the computer's.
      const r = await fetch("/api/pocket/catalogue", { signal: ctl.signal }); clearTimeout(t);
      if (r.ok) { CAT = await r.json(); await kvSet("catalogue", CAT); return CAT; }
    } catch { /* offline: use the copy kept here */ }
    CAT = await kvGet("catalogue") || fail("Open Everyome Pocket once while on the same network as your computer, so it can fetch the manuals.");
    return CAT;
  }
  // Same rules as core/suites.py suggest().
  function suggest(cat, data, aims, limit = 6) {
    const tools = {};
    cat.suites.suites.forEach(s => s.tools.forEach(t => { tools[t.id] = { ...t, suite: s.id, suite_name: s.name }; }));
    let pd = cat.rules.data_types.filter(d => data.includes(d.id) && d.id !== "not_sure");
    const pa = cat.rules.aims.filter(a => aims.includes(a.id));
    if (data.includes("not_sure") && !pd.length && !pa.length) pd = cat.rules.data_types.filter(d => d.id === "not_sure");
    const out = [];
    for (const [tid, t] of Object.entries(tools)) {
      const fd = pd.filter(d => d.tools.includes(tid)).map(d => d.label), fa = pa.filter(a => a.tools.includes(tid)).map(a => a.label);
      if ((!fd.length && !fa.length) || (pd.length && !fd.length)) continue;
      const score = 3 * !!fd.length + 3 * !!fa.length + fd.length + fa.length;
      const reason = [fd.length ? `Fits your data: ${fd.join("; ")}.` : "", fa.length ? `Fits your aim: ${fa.join("; ")}.` : ""].filter(Boolean).join(" ");
      out.push({ ...t, score, reason, both: !!fd.length && !!fa.length });
    }
    out.sort((a, b) => b.score - a.score || (a.ready === b.ready ? 0 : a.ready ? -1 : 1) || a.name.localeCompare(b.name));
    return out.slice(0, limit);
  }

  // ------------------------------------------------------------------ shared lab books (view only) and Copy to…
  const books = () => [{ id: "", name: "My lab book", shared: false, ok: true },
    ...[...SH].map(([id, x]) => ({ id, name: x.name, shared: true, ok: true, viewonly: true, synced: x.synced, unreachable: x.unreachable }))];
  const viewOnly = name => fail(`${name} is view only on a phone or iPad. Copy what you need to your own lab book (Copy to…), or change it on your computer.`);
  function sharedApi(id, route, q, b) {
    const x = SH.get(id) || fail("That shared lab book isn't on this device. Sync with your computer to get it.");
    const v = { docs: x.docs, folders: x.folders };
    const ro = { readonly: `View only on this device (copied from your computer${x.synced ? ` ${x.synced}` : ""}).`, book: id, shared: true };
    switch (route) {
      case "GET /api/notebook": return { books: books(), book: id, root: "", mine: "", tree: at(v, tree) };
      case "GET /api/notebook/entries": return { entries: at(v, () => q("q").trim() ? search(q("q"), q("folder")) : list(q("folder"), q("kind"))) };
      case "GET /api/notebook/entry": return { ...at(v, () => read(q("path"))), ...ro };
      case "GET /api/notebook/protocols": return { protocols: at(v, () => list("", "protocol")) };
      case "GET /api/notebook/protocol-block": return at(v, () => protocolBlock(q("path")));
      case "GET /api/notebook/history": return { versions: [] };
      case "GET /api/notebook/bin": return { items: [] };
      case "POST /api/notebook/entry/copy": return copyTo(at(v, () => byPath(b.path)), b, id, x.name);
    }
    return viewOnly(x.name);
  }
  // A copy of a file (from this lab book or a shared one) as a new file in this device's own lab book; it goes to the
  // computer at the next sync like anything made here.
  async function copyTo(src, { to_book, folder }, fromId = "", fromName = "My lab book") {
    if (to_book) viewOnly(SH.get(to_book)?.name || "That lab book");
    if (kindOf(src) === "log") fail("A daily log belongs to its project. Copy the entries you want to share instead.");
    folder = folderOk(folder);
    const st = stem(src.path);
    let path = `${folder}/${st}.html`, n = 1;
    while ([...L.docs.values()].some(d => d.path === path)) path = `${folder}/${st}-${++n}.html`;
    const html = stem(path) === st ? src.html : src.html.split(`${st}_files/`).join(`${stem(path)}_files/`);
    const id = rid();
    const d = { id, path, html, files: [], base: null, dirty: true,
      meta: { ...src.meta, id, created: now(), modified: now(), author: await who(), version: 1, protocols: protocolRefs(html),
        copied_from: { book: fromId, book_name: fromName, path: src.path, id: src.id,
          version: +src.meta.version || 1, author: String(src.meta.author || ""), copied: now() } } };
    delete d.meta.modified_by;
    // Intent: attachments come along when this device has them (its own lab book's); a shared book's stay on the drive.
    for (const name of src.files || []) {
      const f = await get("files", `${src.id}/${name}`);
      if (f) { await put("files", { key: `${id}/${name}`, doc: id, name, blob: f.blob, dirty: true }); d.files.push(name); }
    }
    await saveDoc(d);
    return read(path);
  }

  // ------------------------------------------------------------------ the /api/... calls app.js and notebook.js make
  async function api(path, { method = "GET", body } = {}) {
    await load();
    const u = new URL(path, location.origin), p = u.pathname, q = k => u.searchParams.get(k) || "", b = body || {};
    const route = `${method} ${p}`;
    if (p.startsWith("/api/notebook") && q("book")) return sharedApi(q("book"), route, q, b);
    let m;
    switch (true) {
      case route === "GET /api/state": return { connected: false, pocket: true };
      case route === "GET /api/benchling/status": return {};
      case route === "GET /api/modules": return { modules: (await catalogue()).modules, problems: [], community: false };
      case route === "GET /api/suites": return (await catalogue()).suites;
      case route === "POST /api/suggest": return { suggestions: suggest(await catalogue(), b.data || [], b.aims || []) };
      case !!(m = p.match(/^\/api\/modules\/([^/]+)\/manual$/)): {
        const md = (await catalogue()).manuals[decodeURIComponent(m[1])];
        return md != null ? { markdown: md } : fail("This module has no manual yet.");
      }
      case !!(m = p.match(/^\/api\/modules\/([^/]+)\/guides$/)): return (await catalogue()).guides[decodeURIComponent(m[1])] || {};
      case route === "GET /api/notebook": return { books: books(), book: "", mine: "", root: `On this ${deviceKind()}`, tree: tree() };
      case route === "POST /api/notebook/entry/copy": return copyTo(byPath(b.path), b);
      case route === "POST /api/notebook/folder": { const path_ = await makeFolder(b.parent || "", b.name); return { path: path_, root: "", tree: tree() }; }
      case route === "GET /api/notebook/entries": return { entries: q("q").trim() ? search(q("q"), q("folder")) : list(q("folder"), q("kind")) };
      case route === "GET /api/notebook/entry": return read(q("path"));
      case route === "POST /api/notebook/entry": return create(b);
      case route === "POST /api/notebook/entry/update": return update(b);
      case route === "POST /api/notebook/entry/move": return move(b);
      case route === "GET /api/notebook/history": return { versions: await history(q("path")) };
      case route === "POST /api/notebook/entry/delete": return remove(b);
      case route === "POST /api/notebook/folder/delete": return removeFolder(b);
      case route === "GET /api/notebook/bin": return { items: await binList() };
      case route === "POST /api/notebook/bin/restore": return restore(b);
      case route === "POST /api/notebook/bin/purge": return purge(b);
      case route === "GET /api/notebook/protocols": return { protocols: list("", "protocol") };
      case route === "GET /api/notebook/protocol-block": return protocolBlock(q("path"));
      case route === "POST /api/notebook/log": return logAdd(b);
      case route === "POST /api/notebook/root": return fail("On a phone or iPad the lab book is kept in the app, and synced with your computer.");
    }
    fail("That needs Everyome on your computer.");
  }

  // ------------------------------------------------------------------ sync with the computer
  const S = { busy: false, last: "", error: "", timer: null, listeners: new Set() };
  const notify = () => S.listeners.forEach(f => { try { f(); } catch { /* page gone */ } });
  // Intent: a change is sent a few seconds after it is made, so a burst of saves goes in one sync.
  function changed() { clearTimeout(S.timer); S.timer = setTimeout(() => sync({ quiet: true }), 4000); notify(); }
  // Intent: inside the Everyome Pocket app (apple/Pocket) requests to the computer are made by the app, which checks
  // the computer's certificate against the fingerprint from the QR code; in a browser they are ordinary fetches.
  const NATIVE = window.webkit?.messageHandlers?.everyome || null;
  const b64ToBytes = b => Uint8Array.from(atob(b || ""), c => c.charCodeAt(0));
  const blobToB64 = async b => { const u = new Uint8Array(await b.arrayBuffer()); let s = ""; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000)); return btoa(s); };
  async function net(path, { method = "GET", headers = {}, body } = {}) {
    if (!NATIVE) return fetch(path, { method, headers, body });
    const r = await NATIVE.postMessage({ kind: "request", path, method, headers,
      b64: body == null ? null : body instanceof Blob ? await blobToB64(body) : btoa(unescape(encodeURIComponent(body))) });
    if (r.error) throw new TypeError(r.error);  // Intent: like fetch, an unreachable computer is a TypeError.
    const bytes = () => b64ToBytes(r.b64);
    return { ok: r.status >= 200 && r.status < 300, status: r.status,
      json: async () => JSON.parse(new TextDecoder().decode(bytes())), blob: async () => new Blob([bytes()], { type: r.type || "" }) };
  }
  async function call(path, { method = "GET", body, raw, blob = false } = {}) {
    const token = await kvGet("token") || fail("Pair this device with your computer first.");
    const opt = { method, headers: { authorization: `Bearer ${token}` } };
    if (raw !== undefined) opt.body = raw;
    else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["content-type"] = "application/json"; }
    const r = await net(path, opt);
    if (!r.ok) {
      let msg = `The computer said no (${r.status}).`; try { msg = (await r.json()).detail || msg; } catch { /* not JSON */ }
      if (!NATIVE && [404, 405].includes(r.status) && path.startsWith("/api/sync/") && !blob) msg = "This copy is open from the computer itself, which has nothing to sync with. Open it on your phone or iPad.";
      throw new Error(msg);
    }
    return blob ? r.blob() : r.json();
  }
  const unsent = async () => [...L.docs.values()].filter(d => d.dirty).length + (await all("outbox")).length +
    (await all("files")).filter(f => f.dirty).length + (await all("folders")).filter(f => f.dirty).length + (await all("gone")).length;

  async function sync({ quiet = false } = {}) {
    await load();
    if (S.busy || !(await kvGet("token"))) return;
    S.busy = true; S.error = ""; notify();
    const notes = [];
    let pulled = 0;
    try {
      for (const f of (await all("folders")).filter(f => f.dirty)) { await call("/api/sync/folder", { method: "POST", body: { path: f.path } }); await put("folders", { path: f.path, dirty: false }); }
      for (const o of await all("outbox")) { await call("/api/sync/log", { method: "POST", body: o }); await del("outbox", o.n); }
      // Intent: files deleted here go to the computer's Bin before anything is pulled, so they don't come back.
      for (const g of await all("gone")) {
        await call(g.folder ? "/api/sync/delete-folder" : "/api/sync/delete", { method: "POST", body: g.folder ? { path: g.folder } : { id: g.id } });
        await del("gone", g.id);
      }
      for (const d of [...L.docs.values()].filter(x => x.dirty)) {
        const r = await call("/api/sync/doc", { method: "POST", body: { id: d.id, path: d.path, meta: d.meta, html: d.html, base: d.base || "" } });
        if (r.conflict && d.base) notes.push(`${d.meta.title} was changed on the computer too. This version is the one kept; the computer's is under Earlier versions there.`);
        if (r.id !== d.id) { L.docs.delete(d.id); await del("docs", d.id); }
        await saveSynced(r, d.files);
      }
      for (const f of (await all("files")).filter(f => f.dirty)) {
        const d = L.docs.get(f.doc);
        if (d) await call(`/api/sync/file?id=${encodeURIComponent(d.id)}&name=${encodeURIComponent(f.name)}`, { method: "POST", raw: f.blob });
        await put("files", { ...f, dirty: false });
      }
      // Then everything the computer has that this device doesn't (or has an older copy of).
      const man = await call("/api/sync/manifest");
      for (const p of man.folders) if (!L.folders.has(p)) { L.folders.add(p); await put("folders", { path: p, dirty: false }); }
      const there = new Set(man.docs.map(x => x.id));
      for (const x of man.docs) {
        const d = L.docs.get(x.id);
        if (d && (d.dirty || d.base === x.hash)) continue;
        await saveSynced(await call(`/api/sync/doc?id=${encodeURIComponent(x.id)}`)); pulled++;
      }
      // Intent: files deleted on the computer go here too, unless they have changes here that weren't sent; and a daily
      // log started here (its notes already sent) gives way to the computer's log for that project.
      const synced = new Set([...L.docs.values()].filter(d => d.base).map(d => d.path));
      for (const d of [...L.docs.values()])
        if (!d.dirty && (d.base ? !there.has(d.id) : synced.has(d.path))) { L.docs.delete(d.id); await del("docs", d.id); pulled++; }
      // Intent: folders deleted on the computer go here too, once nothing in them is waiting to be sent.
      const kept = new Set(man.folders);
      for (const f of await all("folders"))
        if (!f.dirty && !kept.has(f.path) && ![...L.docs.values()].some(d => d.path.startsWith(f.path + "/"))) { L.folders.delete(f.path); await del("folders", f.path); pulled++; }
      // Attachments: copied here up to 25 MB each; bigger ones stay on the computer.
      for (const x of man.docs) for (const f of x.files) {
        if (f.size > 25 * 1024 * 1024 || await get("files", `${x.id}/${f.name}`)) continue;
        const blob = await call(`/api/sync/file?id=${encodeURIComponent(x.id)}&name=${encodeURIComponent(f.name)}`, { blob: true });
        await put("files", { key: `${x.id}/${f.name}`, doc: x.id, name: f.name, blob, dirty: false });
      }
      // Shared lab books: a view-only copy of each (text only; attachments stay on the lab drive), refreshed whenever
      // the computer can reach the drive. One the computer can't reach now keeps the copy from last time.
      const listed = new Set();
      for (const sb of man.shared || []) {
        listed.add(sb.book);
        const x = shBook(sb.book, sb.name); x.name = sb.name;
        if (sb.unreachable) { x.unreachable = true; continue; }
        try {
          const keep = new Set(sb.docs.map(d => d.id));
          for (const d of sb.docs) {
            const have = x.docs.get(d.id);
            if (have && have.base === d.hash) {
              if (have.path !== d.path) { have.path = d.path; await put("shared", have); pulled++; }
              continue;
            }
            const r = await call(`/api/sync/doc?id=${encodeURIComponent(d.id)}&book=${encodeURIComponent(sb.book)}`);
            const doc = { key: `${sb.book}/${r.id}`, book: sb.book, id: r.id, path: r.path, meta: { ...r.meta, id: r.id }, html: r.html, base: r.hash,
              files: (r.files || []).map(f => f.name) };
            x.docs.set(r.id, doc); await put("shared", doc); pulled++;
          }
          for (const id of [...x.docs.keys()]) if (!keep.has(id)) { x.docs.delete(id); await del("shared", `${sb.book}/${id}`); pulled++; }
          x.folders = new Set(sb.folders || []); x.unreachable = false; x.synced = now();
        } catch (e) {
          if (e.name === "TypeError") throw e;  // Intent: the computer itself went away; reported as usual.
          x.unreachable = true;                // Intent: the lab drive dropped out mid-sync; keep what came.
        }
      }
      for (const [id, x] of [...SH]) if (!listed.has(id)) {
        // Intent: a shared lab book removed on the computer goes from here too.
        for (const d of x.docs.keys()) await del("shared", `${id}/${d}`);
        SH.delete(id); pulled++;
      }
      await kvSet("sharedBooks", [...SH].map(([id, x]) => ({ id, name: x.name, synced: x.synced, unreachable: x.unreachable, folders: [...x.folders] })));
      S.last = now(); await kvSet("last", S.last);
      if (!quiet || notes.length) window.toast?.(notes.join(" ") || "In step with your computer.", !notes.length);
    } catch (e) {
      S.error = e.name === "TypeError" ? "Couldn't reach your computer. Is Everyome open there, and are you on the same Wi-Fi?" : e.message;
      if (!quiet) window.toast?.(S.error);
    } finally { S.busy = false; notify(); }
    // Intent: show what came from the computer, without moving a page that is being read (or edited) for nothing.
    if (pulled && typeof ST !== "undefined" && ST.page === "notebook" && !NB.edit && !document.querySelector(".modal")) go("notebook");
  }
  async function saveSynced(r, files) {
    const d = { id: r.id, path: r.path, meta: { ...r.meta, id: r.id }, html: r.html, base: r.hash, dirty: false,
      files: [...new Set([...(r.files || []).map(f => f.name), ...(files || [])])] };
    L.docs.set(d.id, d); await put("docs", d);
  }
  async function pair(code, name) {
    const r = await net("/api/sync/pair", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ code, name }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) fail(!NATIVE && [404, 405].includes(r.status) ? "This copy is open from the computer itself. Open it on your phone or iPad." : d.detail || "Pairing didn't work.");
    await kvSet("token", d.token); await kvSet("device", d.device.name);
    await sync();
  }

  // ------------------------------------------------------------------ the Settings page on the phone
  async function settingsView(el) {
    await load();
    const paired = !!(await kvGet("token")), n = await unsent();
    const where = NATIVE ? (await NATIVE.postMessage({ kind: "info" }).catch(() => ({}))).host || "your computer" : location.hostname;
    S.last = S.last || await kvGet("last", "");
    el.innerHTML = `<div class="kicker"><span class="medal" aria-hidden="true">✦</span><span class="label">Settings</span></div><h1>Sync with your computer</h1>
      <p class="lede">This ${esc(deviceKind())} keeps its own copy of your lab book, so it works anywhere. When it is on the same Wi-Fi as the computer
      running Everyome, changes go both ways, straight between the two: nothing goes through anyone else's servers.</p>
      ${paired ? `<div class="card"><p>Paired as <b>${esc(await kvGet("device", deviceKind()))}</b> with Everyome on <b>${esc(where)}</b>.</p>
          <p class="small">${S.busy ? "Syncing…" : S.last ? `Last in step: ${esc(S.last)}.` : "Not synced yet."} ${n ? `${n} change${n > 1 ? "s" : ""} waiting to be sent.` : "Nothing waiting to be sent."}</p>
          ${S.error ? `<div class="notice warn small">${esc(S.error)}</div>` : ""}
          <div class="row"><button class="btn primary" id="pksync" ${S.busy ? "disabled" : ""}>Sync now</button><button class="btn" id="pkunpair">Unpair</button></div></div>`
        : NATIVE ? `<div class="card"><p>On the computer, open Everyome, go to <b>Settings → Phone and iPad</b>, and choose <b>Add a phone or iPad</b>.
            Then scan the code it shows. Both need to be on the same Wi-Fi.</p>
          <div class="row"><button class="btn primary" id="pkscan">Scan the code</button></div></div>`
        : `<div class="card"><p>On the computer, open Everyome, go to <b>Settings → Phone and iPad</b>, and choose <b>Add a phone or iPad</b>. Then type the 6-digit code it shows.</p>
          <label class="field"><span>Code</span><input type="text" id="pkcode" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="123456"></label>
          <label class="field"><span>Name for this device</span><input type="text" id="pkname" value="${esc(deviceKind() === "this device" ? "" : `My ${deviceKind()}`)}" placeholder="e.g. Lab iPad"></label>
          <div class="row"><button class="btn primary" id="pkpair">Pair</button></div></div>`}
      <h2>What's here</h2><div class="card"><ul>
        <li><b>Lab book</b>: read, write and edit entries, protocols and daily logs; add photos from the camera.</li>
        <li><b>Analysis</b>: find the right analysis for your data, read the manuals and try the playgrounds.</li>
        <li>Analyses themselves run in Everyome on your computer or cluster.</li></ul></div>
      <p class="small muted" style="margin-top:22px">Everyome was created by Helen R Horkan PhD. Please cite it when you use it.</p>`;
    const redraw = () => { if (ST.page === "prefs" && el.isConnected) settingsView(el); };
    S.listeners.clear(); S.listeners.add(redraw);
    if (paired) {
      el.querySelector("#pksync").onclick = () => sync();
      el.querySelector("#pkunpair").onclick = async () => {
        if (!confirm(`Unpair? Your lab book stays on this ${deviceKind()}${n ? `, but ${n} change(s) not yet sent stay here only` : ""}. Pair again to sync.`)) return;
        await del("kv", "token"); if (NATIVE) NATIVE.postMessage({ kind: "unpaired" }); redraw();
      };
    } else if (NATIVE) el.querySelector("#pkscan").onclick = () => NATIVE.postMessage({ kind: "scan" });
    else el.querySelector("#pkpair").onclick = e => guarded(e.currentTarget, async () => {
      await pair(el.querySelector("#pkcode").value.trim(), el.querySelector("#pkname").value.trim() || deviceKind()); redraw();
    });
  }

  // Intent: sync when the app opens, when the network comes back, when it is brought to the front, and every 5 minutes.
  load().then(async () => { if (await kvGet("token")) sync({ quiet: true }); });
  addEventListener("online", () => sync({ quiet: true }));
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") sync({ quiet: true }); });
  setInterval(() => { if (document.visibilityState === "visible") sync({ quiet: true }); }, 5 * 60 * 1000);
  if (!NATIVE && "serviceWorker" in navigator && isSecureContext && location.pathname === "/") navigator.serviceWorker.register("/sw.js").catch(() => {});

  // ------------------------------------------------------------------ pairing from the QR code (?pair=123456)
  // Intent: the Mac's QR code opens the setup page, whose Open Everyome link carries the code. On an iPhone or iPad
  // a Home Screen app keeps its own storage, apart from Safari's, so it must pair itself: the page asks to be added
  // to the Home Screen first, and the manifest makes the Home Screen app start with the code.
  const PAIR = (new URLSearchParams(location.search).get("pair") || "").match(/^\d{6}$/)?.[0] || "";
  const IOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
  const STANDALONE = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
  if (PAIR) document.querySelector('link[rel="manifest"]')?.setAttribute("href", `/pocket.webmanifest?pair=${PAIR}`);
  const forget = () => window.history.replaceState(null, "", location.pathname);  // Intent: window.history; history() here is an entry's versions.
  async function pairFromLink() {
    if (await kvGet("token")) return forget();
    try { await pair(PAIR, deviceKind() === "this device" ? "Phone" : deviceKind()); forget(); window.toast?.("Paired with your computer. Your lab book is here now.", true); }
    catch (e) { forget(); window.toast?.(`${e.message} Make a new code on the computer, or type one in Sync.`); if (typeof go === "function") go("prefs"); }
  }
  function addToHomeScreen() {
    const d = document.createElement("div");
    d.id = "pkhome";
    d.style.cssText = "position:fixed;inset:0;z-index:9999;background:rgba(11,9,14,.72);display:flex;align-items:flex-end;justify-content:center;padding:16px calc(16px + env(safe-area-inset-bottom))";
    d.innerHTML = `<div class="card" style="max-width:440px;width:100%;margin:0">
      <div class="label">Nearly there</div><h2 style="margin:.2em 0 .4em">Add Everyome to your Home Screen</h2>
      <ol style="padding-left:1.2em;margin:0 0 12px"><li>Tap <b>Share</b> <span aria-hidden="true">⎙</span> at the bottom of Safari (iPad: top right).</li>
      <li>Tap <b>Add to Home Screen</b>, then <b>Add</b>.</li>
      <li>Open <b>Everyome</b> from your Home Screen. It pairs itself with your computer.</li></ol>
      <p class="small muted">The Home Screen app keeps its own copy of your lab book, so pair it from there, not here.</p>
      <div class="row"><button class="btn" id="pksafari">Use it in Safari instead</button></div></div>`;
    document.body.appendChild(d);
    d.querySelector("#pksafari").onclick = () => { d.remove(); pairFromLink(); };
  }
  // Intent: the iPhone/iPad app calls this after the camera reads an everyome://pair code.
  async function pairFromApp(code, name) {
    try { await load(); await pair(code, name); window.toast?.("Paired with your computer. Your lab book is here now.", true); if (typeof go === "function") go("notebook"); }
    catch (e) { window.toast?.(`${e.message} Make a new code on the computer and scan it again.`); if (typeof go === "function") go("prefs"); }
  }
  if (PAIR && !NATIVE) addEventListener("load", async () => {
    await load();
    if (IOS && !STANDALONE && !(await kvGet("token"))) addToHomeScreen();
    else pairFromLink();
  });

  return { api, attach, fixFiles, sync, pair, pairFromApp, settingsView, catalogue, deviceKind, native: !!NATIVE, _L: L };
})();
