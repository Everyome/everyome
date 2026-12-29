# Everyome on your phone or iPad (Everyome Pocket)

Everyome Pocket puts part of Everyome on an iPhone, iPad or Android device:

- **Lab book.** Read, write and edit entries, protocols and daily logs. Add photos from the camera, add plate maps and protocols, and print or save as PDF.
- **Find an analysis.** Use the suites and the "Find the right analysis" picker.
- **Manuals and playgrounds** for every analysis.

Analyses themselves still run in Everyome on your computer or cluster.

The phone keeps its own copy of your lab book, so it works anywhere, even with no signal. Changes go both ways when the phone and the computer are on the same Wi-Fi and Everyome is open on the computer. They go **straight between the two**; nothing goes through anyone else's servers.

## Set it up (once per device)

On the computer:

1. Open Everyome and go to **Settings → General → Phone and iPad**.
2. Tick **Let phones and iPads sync with this computer**.
3. If Everyome says the Mac's **firewall is blocking phones**, follow the steps it shows:
   1. Open **System Settings → Network → Firewall → Options…**.
   2. Set **python3.12** to **Allow incoming connections**.
   3. Choose **Check again**.

   If macOS asks whether Python may accept incoming connections, choose **Allow**.
4. Choose **Add a phone or iPad**. Everyome shows a QR code.

On the phone or iPad (same Wi-Fi as the computer):

1. Open the **Camera**, point it at the QR code, and tap the link that appears. The setup page opens; it works for 15 minutes.
2. **Trust the computer** (once per device):
   - **iPhone or iPad:**
     1. Tap **Download the certificate**, then **Allow**.
     2. Open **Settings → Profile Downloaded → Install**.
     3. Open **Settings → General → About → Certificate Trust Settings** and switch on **Everyome Pocket**.
   - **Android:** download the certificate, then open **Settings → Security → Encryption & credentials → Install a certificate → CA certificate**.
3. Back on the setup page, tap **Open Everyome**.
4. Add it to your Home Screen: **Share → Add to Home Screen** (Android: menu → **Install app**). Everyome reminds you.
5. Open Everyome from the Home Screen. **It pairs itself**, and your lab book copies to the device.

The code goes from the QR code into the app, so nothing needs typing.

If you can't use the camera, open **No camera, or the link doesn't open?** in the same window. It gives the address to type and the 6-digit code; Everyome asks for the code in **Sync**.

On an iPhone or iPad, pair from the **Home Screen** app, not from Safari. The Home Screen app keeps its own storage, separate from Safari's.

### Why the certificate?

Phones only run offline web apps from secure (`https://`) pages. Everyome makes its own small certificate authority on your computer for this, kept in `~/.everyome/pocket/`.

That authority is limited: it can only vouch for `.local` names and home or lab network addresses (10.x, 172.16–31.x, 192.168.x). It can never vouch for a real website such as your bank.

Before trusting it, you can check it is the right one. On an iPhone or iPad, open the profile and tap **More Details**. Its SHA-256 fingerprint must match the one in Everyome's Settings on the computer.

## Using it

- **When it syncs:**
  - when you open the app;
  - a few seconds after you save;
  - when the network comes back;
  - every 5 minutes while the app is open.
  - **Sync now** in Settings does it straight away.
- **Away from the computer:** everything still works. Changes wait on the device (Settings shows how many) and go across the next time both are on the same Wi-Fi.
- **Daily logs:** notes you add on the phone are sent as notes. If you also added notes on the computer the same day, both end up in that day's section.
- **Changed in both places:** if an entry was edited on the computer and on the phone between syncs, the phone's version is kept and you are told. Nothing is lost: the computer's version is under **Earlier versions** on the computer.
- **Photos and files:** attachments up to 25 MB each are copied to the phone. Larger ones stay on the computer and show as "on the computer".
- **Deleting:** **Delete** (an entry, protocol or daily log) and **Delete project** / **Delete folder** move it to the Bin on that device. Notes added to a deleted log that hadn't been sent yet go with it. When it syncs, the entry goes to the computer's Bin too, so it can be restored on either. Something deleted on the computer disappears from the phone at the next sync and waits in the computer's Bin. If an entry deleted on one side was changed or restored on the other before they synced, it comes back rather than being lost.
- **History:** the full history of every entry is kept on the computer. The phone shows versions saved on the phone.
- **Who wrote it:** the computer credits entries and notes from the phone to you, with the device's name, for example "hh2891 (Lab iPad)".

## Removing a device

In **Settings → Phone and iPad** on the computer, choose **Remove** next to the device. It keeps its copy but can no longer sync.

To use it again, pair it again with a new code. To remove the app, delete it from the Home Screen.

To stop all syncing, untick **Let phones and iPads sync with this computer**. Everyome then listens only on the computer itself again.

## Networks

The phone finds the computer by its Bonjour name (`Your-Mac.local`), which stays the same when the computer's address changes.

Some institutional Wi-Fi networks keep devices from seeing each other. If the phone can't reach the computer at work:

- try at home;
- or join the computer to the phone's Personal Hotspot;
- or ask IT whether devices on the Wi-Fi can reach each other.

The setup page also shows the computer's numbered address, but the phone treats each address as a separate app with its own copy. Use the `.local` address if you can.

## Keeping the lab book on the phone

Safari keeps the storage of Home Screen apps; Everyome also asks the browser to keep it. Even so, the copy on the computer is the one to back up.

On the computer, keep the lab book folder in a backed-up or synced place (Settings → Lab book folder).

## Shared lab books on the phone

Shared lab books set up on the computer (a lab drive; see [NOTEBOOK.md](NOTEBOOK.md)) come to the phone as a
**view-only copy**, refreshed whenever the computer can reach the drive during a sync. On the phone you can read and
search them, with the date of the copy shown, but not change them. **Copy to…** (or, on a protocol, **Copy to my lab
book to run it**) puts a copy in the phone's own lab book, which syncs back to the computer as usual. Only their text
comes to the phone; attachments stay on the lab drive. If the drive isn't connected at sync time, the phone keeps the
copy it has.

## For developers

| Piece | What it does |
|---|---|
| `core/pocket.py` | The catalogue the phone keeps. The HTTPS server on port 8778 (`make_app`): only the web app, `/api/pocket/catalogue`, playground scripts and the token-protected `/api/sync/*`. The setup page on port 8779. Certificates made with `openssl`. Pairing codes and device tokens. |
| `core/notebook.py` | The sync functions: `sync_manifest`, `sync_get`, `sync_put` (matched by id; moves follow; conflicts keep the computer's version in `.history`), `sync_file_put`, `sync_file`, `sync_folder`; `sync_shared` lists the shared lab books (or `unreachable`) for the manifest's `shared`, read with `GET /api/sync/doc?book=`; no sync route writes to a shared lab book. |
| `static/pocket.js` | Loaded before `app.js`. Answers the app's `/api/...` calls from IndexedDB using the same rules as `notebook.py`, and runs the sync client and the phone's Sync page. |
| `static/pocket.html`, `pocket-sw.js`, `pocket.webmanifest` | The page, its service worker (the app's files, kept on the phone and refreshed in the background) and its manifest. |
| `/pocket` on the main app | Opens it on the computer for a look. Its storage is that browser's, and it can't sync. |

### Tests

- `tests/test_pocket.py`: the server side.
- `tests/test_browser.py::test_pocket_on_a_phone`: the app at phone size.

### Later

A native App Store version, wrapping the same web app. This needs Xcode and an Apple Developer account.
