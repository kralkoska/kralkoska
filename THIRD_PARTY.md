# Zegan Vision 3.0 — third-party build components

This project produces an internal pilot native distribution. The build uses
Python, Tcl/Tk, PyInstaller, cryptography, Pillow, psutil, python-vlc and the
official VideoLAN VLC 3.0.23 runtime. VLC is included unmodified in the native
package; its original bundled notices must remain intact.

VideoLAN runtime and release checksums:
https://download.videolan.org/pub/videolan/vlc/3.0.23/
VLC corresponding upstream source archive:
https://download.videolan.org/pub/videolan/vlc/3.0.23/vlc-3.0.23.tar.xz
VideoLAN licensing information: https://www.videolan.org/legal.html
Python license: https://docs.python.org/3/license.html
PyInstaller: https://pyinstaller.org/
Inno Setup: https://jrsoftware.org/

The native output is for private technical evaluation. Before distributing
outside the organization, review requirements for all included VLC modules
and dependencies, supply required license notices and corresponding source
as applicable, and arrange production code-signing/notarization.
