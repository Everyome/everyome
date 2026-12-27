# everyome.app

The project website is one static page, published by GitHub Pages from this repository.

| File | What |
|---|---|
| `site/index.html`, `site/style.css` | The page, in the app's Instrument look; Creation by default, with the other house styles offered in the footer (light and dark follow the reader's system) |
| `site/schemes.py` | Writes `schemes.css` and `schemes.json` from the app's house styles in `everyome/static/themes.json`, so the site's colours always match the app |
| `site/CNAME` | The custom domain, `everyome.app`, kept for reference; with Actions deploys GitHub takes the domain from **Settings → Pages → Custom domain** (set 2026-12-16) |
| `site/build.sh` | Assembles `_site/`: the page with `{{VERSION}}` filled in from `everyome/__init__.py`, the logo from `docs/brand/`, the favicon and fonts (IBM Plex, JetBrains Mono) from `everyome/static/`, the colour schemes (`site/schemes.py`) and `install.sh` |
| `.github/workflows/pages.yml` | Builds and publishes on every push to `main` |

Because `install.sh` is copied from `main`, `curl -fsSL https://everyome.app/install.sh | bash` runs the same script
as the `raw.githubusercontent.com` address in the README.

## Preview locally

```bash
bash site/build.sh /tmp/everyome-site && python -m http.server -d /tmp/everyome-site 8090
```

## One-time setup

1. GitHub: **Settings → Pages → Build and deployment → Source: GitHub Actions**, and **Custom domain:
   `everyome.app`** (both done 2026-12-16). Tick **Enforce HTTPS** once the certificate is issued.
2. DNS (Cloudflare, zone `everyome.app`). Set each record to **DNS only** (grey cloud) so GitHub can issue the
   certificate; `.app` domains only work over HTTPS.

   | Type | Name | Content |
   |---|---|---|
   | A | `@` | `185.199.108.153` |
   | A | `@` | `185.199.109.153` |
   | A | `@` | `185.199.110.153` |
   | A | `@` | `185.199.111.153` |
   | AAAA | `@` | `2606:50c0:8000::153` |
   | AAAA | `@` | `2606:50c0:8001::153` |
   | AAAA | `@` | `2606:50c0:8002::153` |
   | AAAA | `@` | `2606:50c0:8003::153` |
   | CNAME | `www` | `everyome.github.io` |

3. Optional: verify the domain for the Everyome organisation (**Organisation settings → Pages → Add a domain**), which
   stops anyone else's repository from claiming it.

GitHub's instructions: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site

## Download counter (`get.everyome.app`)

The Download buttons link to `https://get.everyome.app/mac` and `/windows`, not straight to GitHub. That address is a
small Cloudflare Worker (`site/counter/`) that adds one to that day's count for the file and redirects to the newest
release file on GitHub, so downloads made from the website can be told apart from other GitHub downloads. It stores
only the date, the file and a number: no addresses, cookies or browser details. `https://get.everyome.app/stats`
returns the counts as JSON (`{"rows": [{"date", "file", "downloads"}]}`); the private Everyome Stats app reads it.
Any other path on `get.everyome.app` goes to the install section of this page.

Deploy (a maintainer with the Cloudflare account; counts live in the Workers KV namespace named in `wrangler.toml`):

```bash
cd site/counter && npx wrangler login && npx wrangler deploy
```

The Worker attaches `get.everyome.app` itself (a Custom Domain, proxied); the GitHub Pages records above stay grey.
If a release ever renames `Everyome.dmg` or `Everyome-Setup.exe`, change `FILES` in `site/counter/src/index.js` too
(`tests/test_installers.py` checks they match).
