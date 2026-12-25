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
