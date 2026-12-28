# Everyome as Apple apps (plan and status)

Two apps, published under Helen R Horkan's own Apple Developer account (decided 2026-12-15).

## Why

- **Mac firewall.** Managed Macs (Stowers: Jamf) often block incoming connections to unsigned programs such as Python, so phones can't sync. The same policies allow *signed* software from identified developers. A signed Everyome.app takes the phone connections itself and passes them to Everyome, which then listens only on the Mac.
- **No certificate steps on the phone.** The web version needs a certificate installed and trusted by hand. The app instead learns the Mac's identity (a SHA-256 fingerprint) from the QR code and checks it itself.
- **The App Store.** People expect to find an app there.

## The two apps

| | Everyome Pocket (iPhone, iPad) | Everyome (Mac) |
|---|---|---|
| What | The Pocket web app (`static/pocket.js` and friends) inside a native app | A signed Mac app: sets up its own Python and Everyome on first open (`Setup.swift`, with the uv bundled inside), starts Everyome, shows it in its own window (no browser tab), and relays phone connections |
| Download | App Store (planned) | `Everyome.dmg` from everyome.app, built by `installers/mac/build.sh` (`.github/workflows/installers.yml`; signed and notarized once the Developer ID secrets exist, `docs/RELEASING.md`) |
| Offline | Everything is bundled in the app: the web files, the catalogue (manuals, picker rules) and the playground scripts | n/a |
| Lab book | In the app's own storage (IndexedDB in the web view), synced with the Mac | Files in the lab book folder, as now |
| Pairing | Scan the QR code on the Mac (in the app, or with the Camera, which opens `everyome://pair?...`) | Settings → Phone and iPad → Add a phone or iPad |
| Trust | Pins the Mac's certificate authority by the fingerprint in the QR code | Own CA as now (`core/pocket.py`) |
| Network | Sync calls go through the app (the `everyome` message bridge and URLSession), not the web view's `fetch` | Relays ports 8778/8779 to Everyome on 127.0.0.1 (`EVERYOME_POCKET_BEHIND_APP`) |
| Source | `apple/Pocket/` | `apple/Mac/` (Dock icon, own window and menus; closing the window keeps Everyome running for phones; ⌘Q quits Everyome) |

Shared Swift code (`apple/Shared/`):
- the scheme handler that serves the bundled web files;
- the bridge;
- the pinned HTTPS client.

These build on macOS too, so they are tested without Xcode (`apple/test/`).

## Steps

Done without Xcode or an account (this branch):
1. The server can sit behind the Mac app: it listens on 127.0.0.1 only, and sends its full certificate chain.
2. The pairing link for the app: `everyome://pair?h=<host>&i=<ip>&p=<port>&c=<code>&f=<CA fingerprint>`.
3. `pocket.js` talks to the Mac through the native app when it runs inside one.
4. `apple/build_web.py` gathers the web files, catalogue and playgrounds for the app.
5. Swift sources for both apps, plus a project spec (`apple/project.yml`, XcodeGen), icons and Info.plists.
6. Tests (`tests/test_apple.py`, run with the rest of the suite on a Mac):
   - the iPhone app's shared code, in a real web view on macOS: it loads the bundled web app, refuses a wrong certificate, pairs from an `everyome://pair` link, writes an entry, and syncs it to the Mac;
   - the Mac app's relay: 20 connections and a 3 MB upload, carried to the Pocket server;
   - the Mac app compiles.

   The iPhone-only parts (`PocketApp.swift`, `QRScanner.swift`: the window, camera and URL handling) need Xcode's iOS SDK. They are not compiled yet.

## Layout

| Path | What |
|---|---|
| `apple/Shared/WebBundle.swift` | Serves the bundled web app at `everyome-app://localhost/`, mapping the catalogue and playground paths as the server does |
| `apple/Shared/Bridge.swift` | `window.webkit.messageHandlers.everyome`: `request` (sync call), `info`, `scan`, `unpaired`; opens `everyome://pair` links |
| `apple/Shared/PinnedClient.swift` | Saves where the Mac is; HTTPS that trusts only the Mac's own CA (fingerprint from the QR code), tries the `.local` name and then the IP address; only `/api/sync/*` and `/api/health` |
| `apple/Pocket/` | The iPhone and iPad app: SwiftUI with a web view, camera QR scanner, `Info.plist` (local network and camera reasons, the `everyome` URL scheme), icon |
| `apple/Mac/` | The Mac app: `WebWindow.swift` shows Everyome in a WKWebView window and gives it what a browser would (Save As for downloads, file pickers, print, dialogs, pop-ups; other sites open in the browser); the page's Update button (a newer Everyome is out, `core/updates.py`) asks the app through the `everyomeUpdate` message, which runs Update Everyome; `EveryomeMac.swift` starts `python -m everyome --no-browser` with `EVERYOME_POCKET_BEHIND_APP=1`, relays 8778 → 18778 and 8779 → 18779; asks for the Python if it isn't at `everyome/.venv/bin/python` |
| `apple/Run/RunShared.swift` | A protocol run as the apps see it (`RunSnapshot`, timers), the file the widgets read (`RunStore`: `runs.json` in the app group: `group.app.everyome` on iPhone/iPad, `<team>.app.everyome` on the Mac), widget links (`everyome://open/notebook`, `/tools`, `/run`) and the Live Activity's `RunAttributes` |
| `apple/Pocket/Sources/RunCenter.swift` | Messages from `notebook.js` (`nbNative`, kind `run`): keeps the Live Activity, the alarms (AlarmKit on iOS 26+, else notifications) and the widgets in step with the run |
| `apple/Mac/Sources/MacRunCenter.swift` | The same on the Mac (`everyomeRun` message): notifications for timers, and the widgets |
| `apple/Run/WatchLink.swift` | iPhone → Apple Watch: the runs in progress as WatchConnectivity's application context (latest only), sent by `RunCenter` |
| `apple/Watch/` | Apple Watch app (`EveryomeWatch`, comes with the iPhone app, bundle id `<iPhone id>.watchkitapp`): mirrors each run's step and timers, taps the wrist when one is up while open. The run's Live Activity also shows in the watch's Smart Stack (`supplementalActivityFamilies([.small])`, so `PocketWidgets` needs iOS 18). `Watch/Complications/` (`WatchComplications`, `<iPhone id>.watchkitapp.complications`): watch-face complications (circular, corner, rectangular, inline) with the step and next timer, read from the app group (`group.app.everyome`) that `WatchLink` writes on the watch. Timer changes also go by `transferCurrentComplicationUserInfo` while the complication is on the face (about 50 a day), which wakes the watch app in the background (`.backgroundTask(.watchConnectivity)`) |
| `apple/Widgets/` | One SwiftUI source for both widget extensions (`PocketWidgets`, `MacWidgets`): the widget (small, medium; on iPhone/iPad also Lock Screen sizes) and the Live Activity (Lock Screen, Dynamic Island). Info.plists and entitlements per platform |
| `apple/build_web.py` | Gathers the web app into `apple/Pocket/Web` (Xcode runs it before each build; not committed) |
| `apple/project.yml` | The Xcode project, generated with `xcodegen` (the `.xcodeproj` is not committed) |
| `apple/test/` | Test-only programs run by `tests/test_apple.py` |

Bundle IDs are `app.everyome.pocket` and `app.everyome.mac`, matching the everyome.app domain (registered 2026-12-16). They must be unique on Apple's side and can't change after the first App Store release.

## Building (once Xcode is installed)

1. `brew install xcodegen` (or download it from <https://github.com/yonaskolb/XcodeGen>), then `cd apple && xcodegen`.
2. Open `apple/Everyome.xcodeproj`.
3. For each target, set your team under Signing & Capabilities (or put your team ID in `project.yml`).
4. Choose the **Pocket** scheme and an iPhone simulator, then Run.
   - This Mac's `xcode-select` points at the Command Line Tools (changing it needs an admin). For `xcodebuild`/`xcrun simctl` in Terminal, start the command with `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer`. Xcode itself doesn't need this.
   - The Info.plists and entitlements are kept by hand (`INFOPLIST_FILE`, `CODE_SIGN_ENTITLEMENTS`). Don't add `info:`/`entitlements:` to `project.yml`, or `xcodegen` rewrites them.
5. To pair a simulator, scan nothing: on the Mac, copy the app link from Add a phone or iPad, then `xcrun simctl openurl booted '<link>'`. Note that a simulator runs on the Mac, so it reaches the Mac's address directly. iOS asks "Open in Everyome?" first.

Checked in the iPhone simulator (2026-12-16): it loads offline, pairs from the link, syncs both ways (a project and a daily-log note to the Mac, and a note from the Mac back), shows the app's own Unpair/leave dialogs, and prints, or saves as PDF, through the system print sheet. Debug builds send page errors to the device log (`page:` lines).

Checked on a real iPhone and this Mac (2026-12-16), with Helen's free Personal Team (apps stop opening after 7 days):
- Pocket installed on her iPhone as `app.everyome.pocket.trial`, and the Mac app as `app.everyome.mac.trial` (`~/Applications/Everyome Mac trial.app`). The `.trial` IDs are set only in the generated, uncommitted project, so the real IDs stay free for the paid team.
- On the Stowers network the managed firewall blocked Python, so pairing timed out. With the Mac app in front, the firewall allowed the app and the phone paired. A Personal Team (Apple Development) signature was enough for this Mac.

Checked in the iPhone simulator (2026-12-24): protocol timers with the Live Activity (Lock Screen card with the step,
countdown, progress bar and other timers; Dynamic Island compact and expanded), the timer's notification while locked,
timers kept through closing the app, widget links opening the run from a cold start, and the widget file in the app
group. The simulator refused AlarmKit without asking, so the system alarm itself needs checking on a phone. Widget
layouts were rendered on the Mac (the shared SwiftUI views).

Widgets and the Live Activity need an app group (`group.app.everyome`). Free Personal Teams may not be able to sign
one; if Xcode refuses, the widgets wait for the paid team, but the Live Activity and timers don't need it.

Needs Helen:
1. **Join the Apple Developer Program** as an individual: <https://developer.apple.com/programs/enroll/>. It costs $99 a year and needs your Apple ID with two-factor authentication.
2. **Install Xcode** from the App Store or Self Service+. It needs about 40 GB.
3. In Xcode, **sign in** with that Apple ID (Settings → Accounts).

Then (with Xcode):
1. Generate the project.
2. Run Pocket in the iPhone and iPad simulators, then on your own phone.
3. TestFlight.
4. App Store review.
5. Sign and notarize the Mac app with a Developer ID certificate, so it can be downloaded and opened without warnings.

## Licence

Everyome is GPL-3.0-or-later. App Store terms add restrictions the GPL doesn't allow. As the copyright holder, Helen can publish her own code there under separate terms (CLAUDE.md: "Copyright Helen R Horkan, who may also license her own code to others separately").

Outside contributions are GPL only. Before an App Store release:
- check whether any are in the app;
- if so, get their authors' permission, or leave them out.

Check with Stowers' technology transfer office as well. The source stays GPL on GitHub either way.

## Later

- Bundle Python inside the Mac app, so it no longer needs a separate install.
- A Mac App Store version (sandboxing would need more work).

Apple Watch (2026-12-24, installed on a real watch 2026-12-27): built into the iPhone app. Getting a watch ready the first
time: with the paired iPhone plugged in, open Xcode → Window → Devices and Simulators and click **+ (Add device)**; only
while that window is open does Developer Mode appear on the watch (Settings → Privacy & Security). Turn it on, confirm
after the restart, and pair the watch with the Mac from the watch. Then build the `EveryomeWatch` scheme for the watch
with `-allowProvisioningUpdates` (this adds the watch to the signing profile) and install with
`xcrun devicectl device install app --device <watch UDID> Debug-watchos/Everyome.app`. Apps can't be opened on a
charging watch in nightstand mode.
