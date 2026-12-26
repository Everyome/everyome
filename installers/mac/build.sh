#!/usr/bin/env bash
# Build the downloadable Mac app: Everyome.app (Apple silicon and Intel) with the pinned uv inside, signed, in
# Everyome.dmg. On first open the app sets up its own Python and Everyome (apple/Mac/Sources/Setup.swift).
#
#   installers/mac/build.sh [OUT]          (default OUT: build/installers)  -> OUT/Everyome.dmg
#   installers/mac/build.sh OUT --test     also runs the built app's first-launch setup and starts Everyome
#
# Needs Xcode and XcodeGen (brew install xcodegen). Signing, from the environment:
#   MAC_SIGN_IDENTITY   "Developer ID Application: …" in the keychain. Unset: ad-hoc signature, so people who
#                       download it see "Apple could not verify…" and use System Settings → Privacy & Security →
#                       Open Anyway once (docs/INSTALL.md).
#   NOTARY_KEY, NOTARY_KEY_ID, NOTARY_ISSUER   App Store Connect API key (.p8 path, key ID, issuer ID): notarize
#                       and staple, so it opens with no warning. Only with MAC_SIGN_IDENTITY.
# Created by Helen R Horkan PhD. GPL-3.0-or-later.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"
OUT="$(mkdir -p "${1:-build/installers}" && cd "${1:-build/installers}" && pwd)"
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' everyome/__init__.py)
echo "Building Everyome for Mac (Everyome $VERSION) into $OUT"

# 1. The app, for both kinds of Mac, unsigned for now (uv goes in before signing). The team ID (from the Developer ID
#    name, "… (TEAMID)") names the app group the app and its widgets share: <team>.app.everyome, or app.everyome ad hoc.
TEAM=$(printf '%s' "${MAC_SIGN_IDENTITY:-}" | sed -n 's/.*(\([A-Z0-9]\{10\}\))$/\1/p')
(cd apple && xcodegen generate --quiet)
rm -rf "$OUT/xcode"
xcodebuild -project apple/Everyome.xcodeproj -target EveryomeMac -configuration Release \
    SYMROOT="$OUT/xcode" ARCHS="arm64 x86_64" ONLY_ACTIVE_ARCH=NO CODE_SIGNING_ALLOWED=NO \
    DEVELOPMENT_TEAM="$TEAM" EVERYOME_VERSION="$VERSION" -quiet build
APP="$OUT/xcode/Release/Everyome.app"
WIDGETS="$APP/Contents/PlugIns/EveryomeWidgets.appex"
# The widgets' entitlements with the group filled in (Xcode would do this; here the app is signed by hand).
WENT="$OUT/widgets.entitlements"
sed "s/\$(TeamIdentifierPrefix)/${TEAM:+$TEAM.}/" apple/Widgets/Mac.entitlements > "$WENT"

# 2. uv, checked against installers/uv.json, next to the app's own program.
python3 installers/fetch_uv.py mac "$APP/Contents/MacOS" >/dev/null
cp installers/LICENSE-uv LICENSE "$APP/Contents/Resources/"

# 3. Sign: uv first, then the app around it (hardened runtime, timestamp) when there is a Developer ID.
if [ -n "${MAC_SIGN_IDENTITY:-}" ]; then
    sign=(codesign --force --options runtime --timestamp --sign "$MAC_SIGN_IDENTITY")
    "${sign[@]}" "$APP/Contents/MacOS/uv"
    "${sign[@]}" --entitlements "$WENT" "$WIDGETS"
    "${sign[@]}" --entitlements apple/Mac/Everyome.entitlements "$APP"
else
    echo "No MAC_SIGN_IDENTITY: ad-hoc signature (people will see Apple's 'could not verify' warning once)."
    codesign --force --sign - "$APP/Contents/MacOS/uv"
    codesign --force --sign - --entitlements "$WENT" "$WIDGETS"
    codesign --force --sign - --entitlements apple/Mac/Everyome.entitlements "$APP"
fi
codesign --verify --strict --verbose=1 "$APP"

# 4. The disk image: the app and a shortcut to Applications to drag it onto.
STAGE="$OUT/dmg"
rm -rf "$STAGE" "$OUT/Everyome.dmg" && mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -quiet -volname "Everyome" -fs HFS+ -format UDZO -srcfolder "$STAGE" "$OUT/Everyome.dmg"
rm -rf "$STAGE"

if [ -n "${MAC_SIGN_IDENTITY:-}" ]; then
    codesign --force --timestamp --sign "$MAC_SIGN_IDENTITY" "$OUT/Everyome.dmg"
    if [ -n "${NOTARY_KEY:-}" ]; then
        xcrun notarytool submit "$OUT/Everyome.dmg" --key "$NOTARY_KEY" --key-id "$NOTARY_KEY_ID" \
            --issuer "$NOTARY_ISSUER" --wait
        xcrun stapler staple "$OUT/Everyome.dmg"
    fi
fi
echo "Made $OUT/Everyome.dmg ($(du -h "$OUT/Everyome.dmg" | cut -f1))"

# 5. --test: what a new user's first open does, without the window, then check Everyome starts.
if [ "${2:-}" = "--test" ]; then
    "$APP/Contents/MacOS/Everyome" --setup-only
    PY="$HOME/Library/Application Support/Everyome/env/bin/python"
    "$PY" -c "import everyome, sys; print('Everyome', everyome.__version__, 'on Python', sys.version.split()[0])"
    EVERYOME_JOB_PREFIX="${EVERYOME_JOB_PREFIX:-Claude}" "$PY" -m everyome --no-browser --port 8790 &
    pid=$!
    for _ in $(seq 60); do curl -fs http://127.0.0.1:8790/api/health && break; sleep 1; done
    curl -fs http://127.0.0.1:8790/api/health >/dev/null || { echo "Everyome did not start"; kill "$pid"; exit 1; }
    echo
    curl -fs -X POST -H "x-everyome: quit" http://127.0.0.1:8790/api/quit >/dev/null || kill "$pid"
    wait "$pid" || true
fi
