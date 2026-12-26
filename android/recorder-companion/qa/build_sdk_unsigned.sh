#!/usr/bin/env bash
# Reproduce the local QA build, using official SDK tools only. No signing secrets.
set -euo pipefail
cd "$(dirname "$0")/.."
sdk=${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}
[[ -n "$sdk" ]] || { echo 'Set ANDROID_SDK_ROOT to official SDK 35'; exit 1; }
bt="$sdk/build-tools/35.0.0"
[[ -f "$sdk/platforms/android-35/android.jar" && -x "$bt/aapt2" && -x "$bt/d8" && -x "$bt/zipalign" ]]
out=$(mktemp -d "${TMPDIR:-/tmp}/cybra-recorder-sdk.XXXXXX")
mkdir "$out/gen" "$out/classes" "$out/dex"
sed 's/<manifest xmlns:android=/<manifest package="com.cybra.recorder" xmlns:android=/' app/src/main/AndroidManifest.xml > "$out/AndroidManifest.xml"
"$bt/aapt2" compile --dir app/src/main/res -o "$out/resources.zip"
"$bt/aapt2" link -I "$sdk/platforms/android-35/android.jar" --manifest "$out/AndroidManifest.xml" --java "$out/gen" --min-sdk-version 33 --target-sdk-version 35 --version-code 2 --version-name 0.2-qa -o "$out/unsigned-base.apk" "$out/resources.zip"
find app/src/main/java "$out/gen" -name '*.java' > "$out/source-list"
cat > "$out/Compile.java" <<'JAVA'
import javax.tools.ToolProvider;
public class Compile {
    public static void main(String[] args) {
        var compiler=ToolProvider.getSystemJavaCompiler();
        if (compiler==null) System.exit(2);
        System.exit(compiler.run(null,System.out,System.err,args));
    }
}
JAVA
java "$out/Compile.java" -source 17 -target 17 -classpath "$sdk/platforms/android-35/android.jar" -d "$out/classes" @"$out/source-list"
(cd "$out/classes"; zip -qr "$out/classes.jar" .)
"$bt/d8" --debug --min-api 33 --lib "$sdk/platforms/android-35/android.jar" --output "$out/dex" "$out/classes.jar"
cp "$out/unsigned-base.apk" "$out/unsigned.apk"
(cd "$out/dex"; zip -q -0 "$out/unsigned.apk" classes.dex)
"$bt/zipalign" -f -p 4 "$out/unsigned.apk" "$out/CYBRA-Recorder-QA-unsigned.apk"
"$bt/zipalign" -c -p 4 "$out/CYBRA-Recorder-QA-unsigned.apk"
echo "UNSIGNED_QA_APK=$out/CYBRA-Recorder-QA-unsigned.apk"
