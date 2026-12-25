"""Build a standalone native distribution on a real Windows or macOS host.

The build machine downloads vendor packages. The installed app never downloads
or installs Python or VLC. All artifacts must pass the frozen codec self-test.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
DIST=ROOT/"dist"
OUT=ROOT/"release"
NAME="Zegan Vision"
VERSION="3.0.0"
VLC_VERSION="3.0.23"
BASE=f"https://download.videolan.org/pub/videolan/vlc/{VLC_VERSION}"

def command(*args,**kw):
    print("+",*(str(a) for a in args),flush=True)
    return subprocess.run([str(a) for a in args],check=True,**kw)

def fetch(url,target):
    if not url.startswith("https://"):raise ValueError("HTTPS required")
    req=urllib.request.Request(url,headers={"User-Agent":"ZeganVision-build/3.0"})
    with urllib.request.urlopen(req,timeout=120) as response,open(target,"wb") as out:
        if not response.geturl().startswith("https://"):raise ValueError("Insecure redirect")
        shutil.copyfileobj(response,out)

def verified_download(url,target):
    sidecar=target.with_suffix(target.suffix+".sha256")
    fetch(url+".sha256",sidecar)
    expected=sidecar.read_text(encoding="ascii").split()[0].lower()
    if not re.fullmatch(r"[0-9a-f]{64}",expected):raise RuntimeError("Invalid vendor checksum.")
    fetch(url,target)
    with target.open("rb") as fp:
        actual=hashlib.file_digest(fp,"sha256").hexdigest()
    if actual!=expected:raise RuntimeError("Vendor checksum mismatch.")
    print("Verified SHA256:",actual,flush=True)

def safe_extract(archive,destination):
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            p=PurePosixPath(entry.filename)
            if p.is_absolute() or ".." in p.parts or "\\" in entry.filename or ":" in entry.filename:
                raise RuntimeError("Unexpected archive path.")
            if (entry.external_attr>>16)&0o170000==0o120000:
                raise RuntimeError("Unexpected symbolic link in Windows archive.")
        z.extractall(destination)

def get_windows_vlc(work):
    archive=work/f"vlc-{VLC_VERSION}-win64.zip"
    verified_download(f"{BASE}/win64/{archive.name}",archive)
    root=work/"expanded"
    safe_extract(archive,root)
    choices=[p.parent for p in root.rglob("libvlc.dll") if (p.parent/"plugins").is_dir() and (p.parent/"libvlccore.dll").is_file()]
    if len(choices)!=1:raise RuntimeError("VLC archive layout not recognized.")
    return choices[0]

def get_mac_vlc(work,arch):
    kind={"arm64":"arm64","x86_64":"intel64"}[arch]
    dmg=work/f"vlc-{VLC_VERSION}-{kind}.dmg"
    verified_download(f"{BASE}/macosx/{dmg.name}",dmg)
    mount=work/"mount";mount.mkdir()
    command("hdiutil","attach",dmg,"-readonly","-nobrowse","-mountpoint",mount,"-quiet")
    try:
        source=mount/"VLC.app";dest=work/"VLC.app"
        command("codesign","--verify","--deep","--strict",source)
        command("ditto",source,dest)
        lib=dest/"Contents/MacOS/lib/libvlc.dylib"
        result=command("file","-L",lib,capture_output=True,text=True)
        if not re.search(rf"\b{arch}\b",result.stdout):raise RuntimeError("VLC architecture mismatch.")
        return dest
    finally:
        command("hdiutil","detach",mount,"-quiet")

def freeze(arch):
    args=[sys.executable,"-m","PyInstaller","--noconfirm","--clean","--windowed","--onedir",
          "--distpath",DIST,"--workpath",ROOT/"build"/"pyinstaller", "--specpath",ROOT/"build"/"pyinstaller",
          "--name",NAME,"--paths",ROOT/"app","--hidden-import","vlc",
          "--add-data",str(ROOT/"app"/"assets")+os.pathsep+"assets",
          "--add-data",str(ROOT/"samples")+os.pathsep+"samples",
          "--icon",ROOT/"app"/"assets"/("zegan.icns" if sys.platform=="darwin" else "zegan.ico")]
    if sys.platform=="darwin":
        args += ["--osx-bundle-identifier","com.zeganbilisim.vision",
                 "--target-architecture",arch]
    args += [ROOT/"app"/"main.py"]
    command(*args,cwd=ROOT)

def self_test(executable,work,tag):
    report=work/"self-test.json"
    result=subprocess.run([str(executable),"--self-test",str(report)],timeout=90)
    if not report.is_file():raise RuntimeError("Frozen app did not produce a self-test report.")
    data=json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(data,ensure_ascii=False,indent=2))
    shutil.copy2(report,OUT/f"ZeganVision_{VERSION}_{tag}_test.json")
    if result.returncode or not data.get("ok") or not all(data.get("codecs",{}).get(c,{}).get("decoded") for c in ("h264","h265")):
        raise RuntimeError("Bundled application failed codec self-test; release blocked.")

def mac_release(work,arch):
    vlc=get_mac_vlc(work,arch)
    freeze(arch)
    app=DIST/(NAME+".app")
    helpers=app/"Contents"/"Helpers";helpers.mkdir(exist_ok=True)
    # Copy the signed, intact upstream runtime rather than rewriting vendor RPATHs.
    command("ditto",vlc,helpers/"VLC.app")
    import plistlib
    plist=app/"Contents"/"Info.plist"
    d=plistlib.loads(plist.read_bytes())
    d.update(CFBundleShortVersionString=VERSION,CFBundleVersion=VERSION,
             NSLocalNetworkUsageDescription="Yetkili yerel kamera keşfi ve canlı görüntü için ağ erişimi gerekir.",
             NSHighResolutionCapable=True)
    plist.write_bytes(plistlib.dumps(d))
    shutil.copy2(ROOT/"THIRD_PARTY.md",app/"Contents"/"Resources"/"THIRD_PARTY.md")
    # Re-seal outer app after adding the nested signed runtime.
    command("codesign","--force","--sign","-","--timestamp=none",app)
    command("codesign","--verify","--deep","--strict",app)
    self_test(app/"Contents"/"MacOS"/NAME,work,f"macOS_{arch}")
    stage=work/"dmg-stage";stage.mkdir()
    command("ditto",app,stage/app.name)
    (stage/"Applications").symlink_to("/Applications",target_is_directory=True)
    shutil.copy2(ROOT/"KULLANIM.txt",stage/"OKU.txt")
    dmg=OUT/f"ZeganVision_{VERSION}_macOS_{arch}.dmg"
    command("hdiutil","create","-ov","-volname",NAME,"-srcfolder",stage,"-format","UDZO",dmg)
    command("hdiutil","verify",dmg)

def windows_release(work):
    vlc=get_windows_vlc(work)
    freeze("x86_64")
    folder=DIST/NAME
    shutil.copytree(vlc,folder/"VLC")
    shutil.copy2(ROOT/"THIRD_PARTY.md",folder/"THIRD_PARTY.md")
    shutil.copy2(ROOT/"KULLANIM.txt",folder/"OKU.txt")
    self_test(folder/(NAME+".exe"),work,"Windows_x64")
    paths=[shutil.which("ISCC.exe"),str(Path(os.environ.get("ProgramFiles(x86)",r"C:\Program Files (x86)"))/"Inno Setup 6"/"ISCC.exe")]
    iscc=next((p for p in paths if p and Path(p).is_file()),None)
    if not iscc:raise RuntimeError("Inno Setup 6 must be installed on the build machine.")
    env=dict(os.environ,ZEGAN_BUNDLE=str(folder),ZEGAN_OUTPUT=str(OUT))
    command(iscc,ROOT/"build"/"installer.iss",env=env)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--arch",choices=("arm64","x86_64"))
    args=parser.parse_args()
    current=platform.machine().lower()
    current="x86_64" if current=="amd64" else current
    arch=args.arch or current
    if sys.platform not in ("darwin","win32"):
        raise SystemExit("Native build requires macOS or Windows. Linux can only run source tests.")
    if current!=arch:raise SystemExit("Use a matching native build machine.")
    if sys.platform=="win32" and arch!="x86_64":raise SystemExit("Windows target is x64.")
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="zegan-build-") as tmp:
        work=Path(tmp)
        if sys.platform=="darwin":mac_release(work,arch)
        else:windows_release(work)

if __name__=="__main__":main()
