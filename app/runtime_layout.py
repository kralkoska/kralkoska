"""Resolve video libraries inside a native build. No downloads at runtime."""
import ctypes
import os
import sys
from pathlib import Path
from platform_support import data_dir

def vlc_locations(platform=None, frozen=None, exe=None, home=None):
    p=sys.platform if platform is None else platform
    packaged=bool(getattr(sys,"frozen",False)) if frozen is None else frozen
    exe=Path(sys.executable).resolve() if exe is None else Path(exe)
    h=Path.home() if home is None else Path(home)
    if packaged:
        if p=="darwin":
            return [exe.parent.parent/"Helpers"/"VLC.app"]
        if p=="win32":
            return [exe.parent/"VLC"]
        return []
    if p=="darwin":
        return [data_dir(p,h)/"runtime"/"VLC.app",Path("/Applications/VLC.app"),h/"Applications"/"VLC.app"]
    if p=="win32":
        return [data_dir(p,h)/"runtime"/"VLC",
                Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"VideoLAN"/"VLC"]
    return []

def _first_file(paths):
    return next((p for p in paths if p.is_file()),None)

def configure_vlc(platform=None):
    """Load the matching private runtime, including macOS core before libVLC."""
    p=sys.platform if platform is None else platform
    errors=[]
    for data in vlc_locations(p):
        try:
            if p=="darwin":
                root=data/"Contents"/"MacOS"
                libdir=root/"lib"
                core=_first_file([libdir/"libvlccore.dylib",*sorted(libdir.glob("libvlccore.*.dylib"))])
                lib=_first_file([libdir/"libvlc.dylib",*sorted(libdir.glob("libvlc.*.dylib"))])
                plugins=next((q for q in (root/"plugins",root/"modules") if q.is_dir()),None)
                if not core or not lib or not plugins:
                    raise FileNotFoundError("VLC çekirdek veya eklenti dosyaları eksik.")
                handles=[ctypes.CDLL(str(core),mode=ctypes.RTLD_GLOBAL)]
                handles.append(ctypes.CDLL(str(lib),mode=ctypes.RTLD_GLOBAL))
            elif p=="win32":
                lib=data/"libvlc.dll";plugins=data/"plugins"
                if not lib.is_file() or not plugins.is_dir():
                    raise FileNotFoundError("VLC DLL veya eklentiler eksik.")
                dh=os.add_dll_directory(str(data))
                try:handles=[dh,ctypes.CDLL(str(lib))]
                except OSError:
                    dh.close();raise
            else:
                return []
            os.environ["PYTHON_VLC_LIB_PATH"]=str(lib)
            os.environ["PYTHON_VLC_MODULE_PATH"]=str(plugins)
            os.environ["VLC_PLUGIN_PATH"]=str(plugins)
            return handles
        except (OSError,RuntimeError) as exc:
            errors.append(f"{data.name}: {type(exc).__name__}: {exc}")
            # Native code may have partially loaded. Do not mix distinct copies.
            if not isinstance(exc,FileNotFoundError) or getattr(sys,"frozen",False):break
    if p in ("darwin","win32"):
        raise RuntimeError("; ".join(errors) or "Paket içindeki VLC çalışma zamanı yok.")
    return []
