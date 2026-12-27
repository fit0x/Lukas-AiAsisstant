"""Build Lukas.apk without Gradle: aapt2, javac, d8, zipalign, apksigner."""
import os, secrets, shutil, subprocess, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = Path(os.environ.get("LUKAS_ANDROID_TOOLS", Path.home() / "lukas-android-tools"))
JDK = next((TOOLS / "jdk").glob("*")) / "bin"
BT = next((TOOLS / "sdk" / "bt").glob("*"))
JAR = next((TOOLS / "sdk" / "platform").glob("*")) / "android.jar"
OUT = HERE / "build"
KEYSTORE, PASS = TOOLS / "signing.keystore", TOOLS / "signing.pass"


def run(*args):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, errors="replace")
    if r.returncode:
        sys.exit(f"{Path(str(args[0])).name} failed:\n{r.stdout}\n{r.stderr}")


shutil.rmtree(OUT, ignore_errors=True)
for d in ("gen", "classes", "dex"):
    (OUT / d).mkdir(parents=True)
if not KEYSTORE.exists():                     # the same key must sign every update
    PASS.write_text(secrets.token_urlsafe(24))
    run(JDK / "keytool.exe", "-genkeypair", "-keystore", KEYSTORE, "-storepass", PASS.read_text(), "-keypass",
        PASS.read_text(), "-alias", "lukas", "-keyalg", "RSA", "-keysize", "2048", "-validity", "9000",
        "-dname", "CN=Lukas")
run(BT / "aapt2.exe", "compile", "--dir", HERE / "res", "-o", OUT / "res.zip")
run(BT / "aapt2.exe", "link", "-o", OUT / "base.apk", "-I", JAR, "--manifest", HERE / "AndroidManifest.xml",
    "--java", OUT / "gen", OUT / "res.zip")
sources = list((HERE / "src").rglob("*.java")) + list((OUT / "gen").rglob("*.java"))
run(JDK / "javac.exe", "-encoding", "utf-8", "-nowarn", "-source", "8", "-target", "8", "-bootclasspath",
    f"{JAR}{os.pathsep}{BT / 'core-lambda-stubs.jar'}", "-d", OUT / "classes", *sources)
run(JDK / "java.exe", "-cp", BT / "lib" / "d8.jar", "com.android.tools.r8.D8", "--min-api", "30", "--lib", JAR,
    "--output", OUT / "dex", *(OUT / "classes").rglob("*.class"))
with zipfile.ZipFile(OUT / "base.apk", "a", zipfile.ZIP_DEFLATED) as z:
    z.write(OUT / "dex" / "classes.dex", "classes.dex")
run(BT / "zipalign.exe", "-f", "4", OUT / "base.apk", OUT / "aligned.apk")
run(JDK / "java.exe", "-jar", BT / "lib" / "apksigner.jar", "sign", "--ks", KEYSTORE, "--ks-pass", f"file:{PASS}",
    "--out", HERE / "Lukas.apk", OUT / "aligned.apk")
run(JDK / "java.exe", "-jar", BT / "lib" / "apksigner.jar", "verify", HERE / "Lukas.apk")
(HERE / "Lukas.apk.idsig").unlink(missing_ok=True)
shutil.rmtree(OUT)
print(f"Built {HERE / 'Lukas.apk'} ({(HERE / 'Lukas.apk').stat().st_size // 1024} KB)")
