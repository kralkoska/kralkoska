"""OS-specific paths, safe diagnostics and desktop integration."""
from pathlib import Path, PureWindowsPath
import os
import platform
import shutil
import subprocess
import sys

VERSION = "3.0.0"
IS_MAC = sys.platform == "darwin"
UI_FONT = "Helvetica Neue" if IS_MAC else "Segoe UI"
TAB_CLOSE = "<Command-w>" if IS_MAC else "<Control-w>"

def data_dir(current_platform=None, home=None, environ=None):
    p = sys.platform if current_platform is None else current_platform
    h = Path.home() if home is None else Path(home)
    env = os.environ if environ is None else environ
    if p == "win32":
        base = Path(env.get("LOCALAPPDATA") or (h / "AppData" / "Local"))
    elif p == "darwin":
        base = h / "Library" / "Application Support"
    else:
        base = Path(env.get("XDG_DATA_HOME") or (h / ".local" / "share"))
    return base / "Zegan Bilisim" / "Zegan Vision"

def foreign_record_folder(folder, current_platform=None):
    """Never silently turn an imported foreign absolute archive path into a relative folder."""
    if not folder:
        return False
    p = sys.platform if current_platform is None else current_platform
    if p == "win32":
        return folder.startswith("/") and not folder.startswith("//")
    return bool(PureWindowsPath(folder).drive) or folder.startswith("\\")

def open_directory(path):
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if IS_MAC else "xdg-open", str(path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def diagnostics(engine, root, folder):
    """No device identifiers, network addresses, URLs, credentials or recordings."""
    try:
        free = f"{shutil.disk_usage(folder).free / (1024**3):.1f} GiB"
    except OSError:
        free = "Belirlenemedi"
    try:
        tk_version = root.tk.call("info", "patchlevel")
    except Exception:
        tk_version = "Belirlenemedi"
    return "\n".join([
        f"Zegan Vision {VERSION}",
        f"İşletim sistemi: {platform.system()} {platform.release()}",
        f"İşlemci mimarisi: {platform.machine()}",
        f"Python: {platform.python_version()}",
        f"Tk: {tk_version}",
        f"VLC: {engine.version or 'Kullanılamıyor'}",
        f"Video yöntemi: {engine.backend}",
        f"Kasa diski boş alan: {free}",
        "Durum: " + ("VLC hazır" if engine.instance else (engine.error or "VLC hazır değil")),
    ])
