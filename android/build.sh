#!/bin/bash
# Builds scam-call-shield.apk with the Android SDK tools only (no Gradle). Run it in Git Bash.
set -e
cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-$LOCALAPPDATA/Android/Sdk}" # set ANDROID_HOME if your SDK is somewhere else
TOOLS="$(ls -d "$SDK"/build-tools/* | sort -V | tail -1)"
JAR="$(ls "$SDK"/platforms/*/android.jar | sort -V | tail -1)"
export JAVA_HOME="$(ls -d "/c/Program Files/Java/"jdk* | tail -1)"
export PATH="$JAVA_HOME/bin:$PATH"
echo "tools: $(basename "$TOOLS"), platform: $(basename "$(dirname "$JAR")")"

rm -rf build && mkdir -p build/classes build/gen assets
cp ../static/strings.json assets/strings.json
"$TOOLS/aapt2" compile --dir res -o build/res.zip
"$TOOLS/aapt2" link -I "$JAR" -A assets --java build/gen --manifest AndroidManifest.xml -o build/base.apk build/res.zip
# -parameters: without it, d8 from build-tools 34 crashes on classes made by Java 21 or newer.
javac -nowarn -parameters --release 11 -classpath "$JAR" -d build/classes src/in/scamshield/app/*.java build/gen/in/scamshield/app/R.java
java -cp "$TOOLS/lib/d8.jar" com.android.tools.r8.D8 --release --min-api 26 --lib "$JAR" \
    --output build build/classes/in/scamshield/app/*.class
(cd build && jar uf base.apk classes.dex)
"$TOOLS/zipalign" -f 4 build/base.apk build/aligned.apk
[ -f app.keystore ] || keytool -genkeypair -keystore app.keystore -storepass shieldpass -alias shield \
    -keyalg RSA -validity 1000 -dname "CN=Scam Call Shield test" 2>/dev/null
java -jar "$TOOLS/lib/apksigner.jar" sign --ks app.keystore --ks-pass pass:shieldpass --out scam-call-shield.apk build/aligned.apk
java -jar "$TOOLS/lib/apksigner.jar" verify scam-call-shield.apk && echo "built $(pwd)/scam-call-shield.apk ($(stat -c %s scam-call-shield.apk) bytes)"
"$TOOLS/aapt2" dump badging scam-call-shield.apk | grep -E "^package|sdkVersion|targetSdk|uses-permission"
