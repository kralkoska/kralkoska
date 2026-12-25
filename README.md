# Zegan Vision 3.0 — native build project (source, not the installer)
Version: 3.0.0. Windows x64 / macOS arm64 & Intel.

This is a build project, not a ready-to-run end-user distribution. A native
Windows or macOS runner must produce and test the packages. End users receive
only the final DMG or Setup.exe and do not install any external Python/VLC.
No automatic downloading or administrator privilege escalation occurs at app launch.

## Private CI build
With user authorization, place this project into a private GitHub repository.
Use workflow **Zegan Vision - Native release** (Actions > Run workflow).
On matching native hosts it installs build-only dependencies, downloads official
VLC 3.0.23 and verifies vendor checksums, produces frozen executables with
PyInstaller, embeds the intact VLC runtime, runs a packaged H.264 and H.265
decoder self-test, and produces:
- `ZeganVision_3.0.0_macOS_arm64.dmg`
- `ZeganVision_3.0.0_macOS_x86_64.dmg`
- `ZeganVision_3.0.0_Windows_x64_Kurulum.exe`

A failed codec self-test blocks packaging. The JSON test report contains no
camera data or credentials. GitHub Actions allowances may apply, especially on
private repositories.

## Build locally (developer only)
From the project root on target OS:
```
python -m pip install -r requirements-build.txt
python build/build.py
```
On Windows install Inno Setup 6 on the build machine before compiling.
On macOS use architecture-matched Python; the script uses hdiutil and codesign.
Linux is suitable for unit tests only:
```
PYTHONPATH=app python -m unittest discover -s tests -v
```
Actual camera streams, video display, NVR recording and installation/uninstallation
must also be checked on real target machines. The packaged H.264/HEVC decode
test is independent of camera credentials, tests memory output, not full GUI.
No production signing keys are present. See THIRD_PARTY.md.

## Old version removal
Quit any old Zegan Vision instance. Finder > Applications > Zegan Vision >
Move to Trash. If it is in use restart without opening it before removing.
Do not remove the old Application Support data folder; it contains the vault.
The new release no longer loads the old runtime when frozen.
