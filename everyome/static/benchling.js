/* Benchling: set up the lab's Benchling App, sign in with Benchling, choose a folder, and send protocols and primers.
   Loaded after app.js and uses its helpers. Everything that changes something sends the x-everyome header, which only
   this page can send (see server.py). The client secret is posted once and kept in the system keychain by the server. */
"use strict";

const BL_HEAD = { "x-everyome": "benchling" };
const blPost = (path, body = {}) => api(path, { method: "POST", body, headers: BL_HEAD });

// Intent: one place for "is Benchling ready?", so the Record page and modules can offer the button or point to setup.
async function blReady() {
  const s = await api("/api/benchling/status");
  if (!s.configured) return { ok: false, why: "Benchling isn't set up yet.", s };
  if (!s.signed_in) return { ok: false, why: "Sign in with Benchling first.", s };
  if (!s.folder_id) return { ok: false, why: "Choose a Benchling folder first.", s };
  return { ok: true, s };
}
async function blCheckOrSend() {
  const r = await blReady();
  if (r.ok) return true;
  const go_ = await modal("Benchling", `<p>${esc(r.why)}</p><p>Open the Benchling page to finish setting it up.</p>`,
    [{ text: "Cancel", value: false }, { text: "Open the Benchling page", value: true, primary: true }]);
  if (go_) go("benchling");
  return false;
}
const blLink = (url, text) => url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(text)}</a>` : esc(text);

// Shared by the Record page and modules: send rows of {name, sequence} as DNA oligos and show what happened.
async function blSendOligos(rows) {
  if (!(await blCheckOrSend())) return null;
  const r = await blPost("/api/benchling/push/oligos", { rows });
  const made = r.oligos.filter(o => o.status === "created").length, odd = r.oligos.filter(o => o.status.includes("DIFFERENT"));
  await modal("Primers sent to Benchling", `<p>${made} new, ${r.oligos.length - made} already in Benchling.</p>
    ${odd.length ? `<div class="notice warn">${odd.map(o => esc(o.name)).join(", ")} already exist in Benchling with a different sequence and were left unchanged. Rename the new ones or check them by hand.</div>` : ""}
    <table><thead><tr><th>Primer</th><th>Benchling</th></tr></thead><tbody>${r.oligos.map(o => `<tr><td class="mono">${blLink(o.url, o.name)}</td><td class="small">${esc(o.status)}</td></tr>`).join("")}</tbody></table>`,
    [{ text: "Done", value: true, primary: true }]);
  return r.oligos;
}
async function blSendRecord() {
  if (!(await blCheckOrSend())) return null;
  const r = await blPost("/api/benchling/push/record");
  await modal("Protocol sent to Benchling", `<p>New notebook entry: ${blLink(r.url, r.name)}</p>`, [{ text: "Done", value: true, primary: true }]);
  return r;
}
window.Everyome.benchling = { ready: blReady, sendOligos: blSendOligos, sendRecord: blSendRecord };

VIEWS.benchling = async el => {
  let s = await api("/api/benchling/status");
  const draw = () => {
    el.innerHTML = head("✦", "Get started", "Benchling",
      "Send lab-book protocols and primers to your Benchling notebook. You sign in with your own Benchling account, so everything is created by you and goes only where your Benchling permissions allow.") +
      `<h2>1. Your lab's Benchling App</h2><div class="card">
        ${s.configured ? `<p>Set up for <b class="mono">${esc(s.tenant)}.benchling.com</b> (client ID <span class="mono">${esc(s.client_id)}</span>). The client secret is kept in ${esc(s.store)}.</p>
          <div class="row"><button class="btn small" id="edit">Change</button><button class="btn small" id="forget">Remove from this computer</button></div>` : ""}
        <div id="appform" ${s.configured ? "hidden" : ""}>
          <details ${s.configured ? "" : "open"}><summary>How a Benchling admin makes the app (once per lab)</summary><ol class="small">
            <li>In Benchling, open <b>Feature Settings → Developer Console → Apps</b> and click <b>Create</b>. Choose <b>From scratch</b> and <b>Private</b>, and name it, for example, "Everyome".</li>
            <li>On the app's settings page, add this redirect URI exactly: <code>${esc(s.redirect_uri)}</code></li>
            <li>Generate the <b>client secret</b> (Benchling shows it once) and copy the <b>client ID</b>.</li>
            <li>Open the <b>Version History</b> tab and click <b>Install</b>.</li>
            <li>Paste the details below. Each person then signs in with their own Benchling account.</li></ol>
            <p class="small muted">Creating apps needs Developer Platform access, which a Benchling tenant admin sets in the Tenant Admin Console. Benchling's guide: <a href="https://docs.benchling.com/docs/authentication" target="_blank" rel="noopener">docs.benchling.com/docs/authentication</a>.</p></details>
          <div class="grid g2" style="margin-top:10px">
            <label class="field"><span>Benchling address</span><input type="text" class="mono" name="tenant" value="${esc(s.tenant || "")}" placeholder="yourlab.benchling.com"></label>
            <label class="field"><span>Client ID</span><input type="text" class="mono" name="client_id" value="${esc(s.client_id || "")}"></label>
            <label class="field"><span>Client secret</span><input type="password" class="mono" name="client_secret" autocomplete="off" placeholder="${s.configured ? "Leave empty to keep the saved one" : ""}"><small>Kept in ${esc(s.store)}, never in a file.</small></label>
          </div><div class="row"><button class="btn primary" id="save">Save</button></div></div></div>
      <h2>2. Sign in</h2><div class="card">
        ${!s.configured ? `<p class="muted">Set up the app first.</p>` : s.signed_in
          ? `<p>Signed in with Benchling. The sign-in lasts 30 days from when you last use it.</p><div class="row"><button class="btn small" id="signout">Sign out</button></div>`
          : `<p>Benchling's own page opens; sign in there and approve Everyome. You come back here afterwards.</p><div class="row"><a class="btn primary" href="/api/benchling/signin">Sign in with Benchling</a></div>`}</div>
      <h2>3. Where things go</h2><div class="card">
        ${!s.signed_in ? `<p class="muted">Sign in first.</p>` : `<p>${s.folder_id ? `New entries and primers go to <b>${esc(s.folder_name || s.folder_id)}</b>.` : "Choose the folder new entries and primers go to."}</p>
          <div class="row"><input type="text" id="fq" placeholder="Part of the folder's name" aria-label="Folder name"><button class="btn small" id="find">Find folders</button></div><div id="flist"></div>`}</div>
      <h2>4. Send a protocol file</h2><div class="card">
        <p>Any Markdown protocol becomes a notebook entry, with its headings, tick-box steps and tables. To send a run's protocol, use <b>Send to Benchling</b> on its Record page.</p>
        <div class="row"><input type="file" id="mdfile" accept=".md,.markdown,.txt" aria-label="Markdown protocol file"><button class="btn primary" id="sendmd" ${s.signed_in && s.folder_id ? "" : "disabled"}>Send to Benchling</button></div>
        <p class="small muted">Benchling's API for entry content is in beta, so Benchling may change it.</p></div>`;
    const redraw = async () => { s = await api("/api/benchling/status"); draw(); };
    if ($("#edit", el)) $("#edit", el).onclick = () => { $("#appform", el).hidden = false; };
    if ($("#forget", el)) $("#forget", el).onclick = e => guarded(e.currentTarget, async () => {
      const ok = await modal("Remove Benchling", "<p>This removes the app details, the client secret and your sign-in from this computer. Nothing in Benchling changes.</p>",
        [{ text: "Cancel", value: false }, { text: "Remove", value: true, primary: true }]);
      if (ok) { await blPost("/api/benchling/settings", { forget: true }); await redraw(); toast("Removed.", true); }
    });
    if ($("#save", el)) $("#save", el).onclick = e => guarded(e.currentTarget, async () => {
      const body = {}; $$("#appform input", el).forEach(i => body[i.name] = i.value.trim());
      if (!s.configured && !body.client_secret) throw new Error("Paste the client secret.");
      await blPost("/api/benchling/settings", body); await redraw(); toast("Saved.", true);
    });
    if ($("#signout", el)) $("#signout", el).onclick = e => guarded(e.currentTarget, async () => { await blPost("/api/benchling/signout"); await redraw(); });
    if ($("#find", el)) {
      const find = e => guarded(e?.currentTarget, async () => {
        const r = await api("/api/benchling/folders?q=" + encodeURIComponent($("#fq", el).value));
        $("#flist", el).innerHTML = r.folders.length ? `<ul class="fl" style="margin-top:10px">${r.folders.map(f =>
          `<li tabindex="0" data-id="${esc(f.id)}" data-name="${esc(f.name)}"><span class="ic">▸</span>${esc(f.name)}<span class="sz mono">${esc(f.id)}</span></li>`).join("")}</ul>`
          : `<p class="small muted">No folders found that you can see.</p>`;
      });
      $("#find", el).onclick = find;
      $("#fq", el).addEventListener("keydown", e => { if (e.key === "Enter") find(); });
      $("#flist", el).addEventListener("click", e => {
        const li = e.target.closest("li[data-id]"); if (!li) return;
        guarded(null, async () => { await blPost("/api/benchling/folder", { id: li.dataset.id, name: li.dataset.name }); await redraw(); toast("Folder chosen.", true); });
      });
      $("#flist", el).addEventListener("keydown", e => { if (e.key === "Enter") e.target.click(); });
    }
    $("#sendmd", el).onclick = e => guarded(e.currentTarget, async () => {
      const f = $("#mdfile", el).files[0];
      if (!f) throw new Error("Choose a Markdown file first.");
      const r = await blPost("/api/benchling/push/markdown", { text: await f.text() });
      await modal("Protocol sent to Benchling", `<p>New notebook entry: ${blLink(r.url, r.name)}</p>`, [{ text: "Done", value: true, primary: true }]);
    });
  };
  draw();
};

// Intent: after Benchling's sign-in page sends the browser back, say how it went (the app still opens on Home).
(() => {
  const q = new URLSearchParams(location.search), note = q.get("benchling");
  if (note === null) return;
  history.replaceState(null, "", location.pathname);
  setTimeout(() => note === "signed-in" ? toast("Signed in with Benchling.", true) : toast("Benchling sign-in: " + note), 600);
})();
