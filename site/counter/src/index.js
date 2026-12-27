// Intent: count website downloads without storing anything about the visitor (no IPs, no cookies, no user agents):
// only "how many clicks per file per day". Keys look like d:2026-12-26:mac.
const REL = "https://github.com/Everyome/everyome/releases/latest/download/";
const FILES = { mac: "Everyome.dmg", windows: "Everyome-Setup.exe" };

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const name = url.pathname.replace(/^\/+|\/+$/g, "").toLowerCase();

    if (FILES[name]) {
      // Intent: count only real downloads (GET), and don't make the visitor wait for the count to save.
      if (req.method === "GET") ctx.waitUntil(bump(env, name));
      return Response.redirect(REL + FILES[name], 302);
    }

    if (name === "stats") {
      // Intent: one row per day and file, oldest first, for the stats app and dashboard.
      const rows = [];
      let cursor;
      do {
        const page = await env.COUNTS.list({ prefix: "d:", cursor });
        for (const k of page.keys) {
          const [, date, file] = k.name.split(":");
          rows.push({ date, file, downloads: Number(await env.COUNTS.get(k.name)) || 0 });
        }
        cursor = page.list_complete ? null : page.cursor;
      } while (cursor);
      rows.sort((a, b) => a.date.localeCompare(b.date) || a.file.localeCompare(b.file));
      return new Response(JSON.stringify({ rows }), {
        headers: { "content-type": "application/json", "access-control-allow-origin": "*", "cache-control": "no-store" },
      });
    }

    // Intent: anything else goes to the install section of the website.
    return Response.redirect("https://everyome.app/#install", 302);
  },
};

async function bump(env, file) {
  const key = `d:${new Date().toISOString().slice(0, 10)}:${file}`;
  const n = Number(await env.COUNTS.get(key)) || 0;
  await env.COUNTS.put(key, String(n + 1));
}
