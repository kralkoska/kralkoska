import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
import runtime_layout

class EmbeddedRuntimeTests(unittest.TestCase):
    def test_frozen_mac_never_searches_external_runtime(self):
        exe=Path("/test/Zegan Vision.app/Contents/MacOS/Zegan Vision")
        self.assertEqual(runtime_layout.vlc_locations("darwin",True,exe),
                         [Path("/test/Zegan Vision.app/Contents/Helpers/VLC.app")])
    def test_frozen_windows_uses_sibling_runtime_only(self):
        exe=Path("/test/Zegan Vision/Zegan Vision.exe")
        self.assertEqual(runtime_layout.vlc_locations("win32",True,exe),
                         [Path("/test/Zegan Vision/VLC")])
    def test_mac_core_before_library(self):
        with tempfile.TemporaryDirectory() as folder:
            app=Path(folder)/"VLC.app"
            base=app/"Contents/MacOS"
            lib=base/"lib";lib.mkdir(parents=True)
            (lib/"libvlccore.dylib").touch()
            (lib/"libvlc.dylib").touch()
            (base/"plugins").mkdir()
            with patch.object(runtime_layout,"vlc_locations",return_value=[app]),patch.object(runtime_layout.ctypes,"CDLL") as load,patch.dict(os.environ,{},clear=True):
                handles=runtime_layout.configure_vlc("darwin")
                self.assertEqual([x.args[0] for x in load.call_args_list],[str(lib/"libvlccore.dylib"),str(lib/"libvlc.dylib")])
                self.assertEqual(os.environ["VLC_PLUGIN_PATH"],str(base/"plugins"))
                self.assertEqual(len(handles),2)
    def test_missing_bundled_library_reported(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(runtime_layout,"vlc_locations",return_value=[Path(folder)/"none"]):
            with self.assertRaisesRegex(RuntimeError,"eksik"):
                runtime_layout.configure_vlc("darwin")
