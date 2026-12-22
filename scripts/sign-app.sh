#!/bin/sh
# Sign app bundles on this Mac: scripts/sign-app.sh APP...
#
# macOS ties a permission (the microphone, access to a browser's folder) to an app's signature.
# An ad-hoc signature changes with every rebuild, so each update would lose them. This makes a
# certificate of this Mac's own, once, and signs with it every time. It costs nothing, no Apple
# account is involved, and it is worth nothing on another Mac.
#
# The certificate lives in <home>/signing (0700) in a keychain of its own: the login keychain and
# the keychain search list are never touched. Bot turns cannot read that folder (core/paths.py
# home_private). Without a Leo Bot home, or when anything here fails, the signature is ad-hoc.
set -u
DIR="${LEOBOT_HOME:-$HOME/.leobot}/signing"
KEYCHAIN="$DIR/leobot.keychain-db"
NAME="Leo Bot Local Signing"
SSL=/usr/bin/openssl

make_identity() (
    umask 077
    TMP="$(mktemp -d "$DIR.XXXXXX")" || exit 1
    trap 'rm -rf "$TMP"' EXIT
    "$SSL" rand -hex 24 > "$TMP/password" || exit 1
    PW="$(cat "$TMP/password")"
    printf '%s\n' '[req]' 'distinguished_name=dn' 'x509_extensions=ext' 'prompt=no' '[dn]' "CN=$NAME" \
        '[ext]' 'basicConstraints=critical,CA:false' 'keyUsage=critical,digitalSignature' \
        'extendedKeyUsage=critical,codeSigning' > "$TMP/req.cnf"
    "$SSL" req -x509 -newkey rsa:2048 -nodes -days 7300 -config "$TMP/req.cnf" \
        -keyout "$TMP/key.pem" -out "$TMP/cert.pem" || exit 1
    "$SSL" pkcs12 -export -inkey "$TMP/key.pem" -in "$TMP/cert.pem" -out "$TMP/id.p12" \
        -passout "file:$TMP/password" || exit 1
    K="$TMP/leobot.keychain-db"
    security create-keychain -p "$PW" "$K" && security set-keychain-settings "$K" \
        && security unlock-keychain -p "$PW" "$K" \
        && security import "$TMP/id.p12" -k "$K" -P "$PW" -T /usr/bin/codesign \
        && security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$PW" "$K" || exit 1
    rm -f "$TMP/key.pem" "$TMP/id.p12" "$TMP/req.cnf"
    mv "$TMP" "$DIR"  # whole or not at all
    trap - EXIT
)

# The certificate's fingerprint once its keychain is open, else nothing.
identity() {
    [ -d "$(dirname "$DIR")" ] || return 1
    [ -d "$DIR" ] || make_identity >/dev/null 2>&1 || return 1
    security unlock-keychain -p "$(cat "$DIR/password")" "$KEYCHAIN" >/dev/null 2>&1 || return 1
    "$SSL" x509 -in "$DIR/cert.pem" -noout -fingerprint -sha1 2>/dev/null | sed 's/.*=//;s/://g'
}

ID="$(identity)" || ID=""
for APP in "$@"; do
    if [ -n "$ID" ] && codesign --force --keychain "$KEYCHAIN" --sign "$ID" "$APP" 2>/dev/null \
            && codesign --verify "$APP" 2>/dev/null; then
        continue
    fi
    echo "Signed $APP without this Mac's own certificate: macOS may ask for its permissions again after an update." >&2
    codesign --force --sign - "$APP" || exit 1
done
