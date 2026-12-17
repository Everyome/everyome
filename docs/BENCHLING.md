# Sending protocols and primers to Benchling

Everyome can send a run's lab-book protocol, any Markdown protocol, and primers to your Benchling notebook. You
sign in with your own Benchling account (Benchling's "Delegated Auth"), so everything is created by you and goes
only where your Benchling permissions allow. No personal API key is needed.

## Once per lab: make a Benchling App (a Benchling admin)

Everyome is open source, so it can't ship a Benchling app secret. Each lab, or each Benchling tenant, makes its
own private app:

1. A Benchling tenant admin gives the person making the app **Developer Platform access: Full** (Tenant Admin
   Console → Users → the user → Capability Management).
2. In Benchling, open **Feature Settings → Developer Console → Apps → Create**, choose **From scratch** and
   **Private**, and name it (for example "Everyome").
3. On the app's settings page, add the redirect URI `http://localhost:8777/api/benchling/callback` (Everyome's
   Benchling page shows the exact address if you use another port).
4. Generate the **client secret** (Benchling shows it once) and copy the **client ID**.
5. Open **Version History** and click **Install**.

## Each person

1. Open Everyome's **Benchling** page and enter the Benchling address, client ID and client secret. The secret is
   kept in the macOS Keychain (or the Linux keyring), never in a file.
2. Click **Sign in with Benchling**, sign in on Benchling's page, and approve. The sign-in lasts 30 days from when
   you last use it.
3. Find and choose the folder new entries and primers go to.

Then:
- **Record and write-up → Send to Benchling** makes a notebook entry from the run's protocol.
- **Primer design → Export → Send primers to Benchling** registers the exported primers as DNA oligos. Primers that
  already exist with the same name and sequence are reused; a same-named primer with a different sequence is left
  unchanged and reported.
- **Benchling → Send a protocol file** makes an entry from any Markdown file: headings, tick-box steps, numbered and
  bullet lists, tables, bold, italic, code and links come through.

## Good to know

- Entry content uses Benchling's Documents API, which Benchling labels beta; it may change.
- Benchling has no divider, so `---` lines are dropped.
- Sign out on the Benchling page; **Remove from this computer** also deletes the client secret. To revoke Everyome
  for everyone, a Benchling admin uninstalls the app.

Benchling's documentation: https://docs.benchling.com/docs/authentication and
https://docs.benchling.com/docs/working-with-entries
