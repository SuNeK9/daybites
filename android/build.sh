#!/usr/bin/env bash
# A standalone build using only the Android SDK and a JDK. No Node or app secrets.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
: "${DAYBITES_PUBLIC_ORIGIN:?Set DAYBITES_PUBLIC_ORIGIN to the HTTPS origin of your own site}"
if [[ -n "${JAVA_HOME:-}" ]]; then export PATH="$JAVA_HOME/bin:$PATH"; fi
SDK="${ANDROID_HOME:?Set ANDROID_HOME to your Android SDK directory}"
BT="${BUILD_TOOLS:-$SDK/build-tools/36.0.0}"
JAR="$SDK/platforms/android-36/android.jar"
[[ -x "$BT/aapt2" ]] || BT="$SDK/android-16"
[[ -f "$JAR" ]] || JAR="$SDK/android-36/android.jar"
[[ -f "$JAR" && -x "$BT/aapt2" ]] || { echo "Install Android SDK platform 36 and build-tools 36.0.0"; exit 1; }
OUT=../output/android
mkdir -p "$OUT" ../tmp
T=$(mktemp -d ../tmp/android-build.XXXXXXXX)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/classes" "$T/dex" "$T/gen"
python3 configure.py "$T"
cp -R res "$T/res"
mkdir -p "$T/res/drawable-nodpi"
cp ../public/icon-512.png "$T/res/drawable-nodpi/brand.png"
"$BT/aapt2" compile --dir "$T/res" -o "$T/res.zip"
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml -A "$T/assets" --java "$T/gen" -o "$T/base.apk" "$T/res.zip"
javac -encoding UTF-8 -source 8 -target 8 -Xlint:-options -bootclasspath "$BT/core-lambda-stubs.jar:$JAR" -d "$T/classes" $(find src "$T/gen" -name '*.java')
java -cp "$BT/lib/d8.jar" com.android.tools.r8.D8 --min-api 26 --lib "$JAR" --output "$T/dex" $(find "$T/classes" -name '*.class')
zip -q -j "$T/base.apk" "$T/dex/classes.dex"
"$BT/zipalign" -f -p 4 "$T/base.apk" "$T/aligned.apk"
KEYDIR="${DAYBITES_SIGNING_DIR:-$HOME/.android/daybites-selfhost}"
mkdir -p "$KEYDIR"
KS="$KEYDIR/signing.p12"
if [[ ! -e "$KS" && ! -e "$KEYDIR/pass" ]]; then
    openssl rand -hex 32 > "$KEYDIR/pass"
    keytool -genkeypair -keystore "$KS" -storetype PKCS12 -storepass:file "$KEYDIR/pass" -keyalg RSA -keysize 3072 -validity 10000 -alias daybites -dname "CN=DayBites Beta"
fi
VERSION=$(sed -n 's/.*android:versionName="\([^"]*\)".*/\1/p' AndroidManifest.xml)
APK=DayBites-$VERSION.apk
java -jar "$BT/lib/apksigner.jar" sign --ks "$KS" --ks-pass "file:$KEYDIR/pass" --ks-key-alias daybites --v4-signing-enabled false --out "$T/$APK" "$T/aligned.apk"
java -jar "$BT/lib/apksigner.jar" verify --verbose --print-certs "$T/$APK"
"$BT/zipalign" -c -p 4 "$T/$APK"
cp "$T/$APK" "$OUT/$APK"
(cd "$OUT" && shasum -a 256 "$APK" >"$APK.sha256")
python3 - "$OUT/$APK" <<'PY'
import sys, json, os, hashlib, pathlib, xml.etree.ElementTree as ET
apk = pathlib.Path(sys.argv[1])
manifest = ET.parse("AndroidManifest.xml").getroot()
prefix = "{http://schemas.android.com/apk/res/android}"
meta = dict(versionName=manifest.get(prefix+"versionName"),versionCode=int(manifest.get(prefix+"versionCode")),
    sha256=hashlib.sha256(apk.read_bytes()).hexdigest(),bytes=apk.stat().st_size,
    notes=os.getenv("DAYBITES_NOTES","支持语音输入。点发送键左边的麦克风，说完点勾，核对文字后再发送。"))
apk.with_suffix(".json").write_text(json.dumps(meta,ensure_ascii=False), encoding="utf8")
PY
