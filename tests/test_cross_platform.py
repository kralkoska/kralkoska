import ctypes as C
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import discovery
from platform_support import data_dir,foreign_record_folder,diagnostics
from player import Engine

class CrossPlatform(unittest.TestCase):
    def test_data_location(self):
        h=Path("/example")
        self.assertEqual(data_dir("darwin",h,{}),h/"Library/Application Support/Zegan Bilisim/Zegan Vision")
        self.assertEqual(data_dir("win32",h,{"LOCALAPPDATA":"/saved"}),Path("/saved/Zegan Bilisim/Zegan Vision"))
        self.assertEqual(data_dir("linux",h,{}),h/".local/share/Zegan Bilisim/Zegan Vision")
    def test_foreign_archive(self):
        self.assertTrue(foreign_record_folder(r"C:\Cameras","darwin"))
        self.assertTrue(foreign_record_folder(r"\\server\NVR","darwin"))
        self.assertTrue(foreign_record_folder("/Volumes/Disk/NVR","win32"))
        self.assertFalse(foreign_record_folder("/Volumes/Disk/NVR","darwin"))
        self.assertFalse(foreign_record_folder(r"C:\Cameras","win32"))
        self.assertFalse(foreign_record_folder("","darwin"))
    def test_mac_ping_and_arp(self):
        with patch.object(discovery.sys,"platform","darwin"),patch("discovery.subprocess.run") as run,patch("discovery.list_adapters",return_value=[{"name":"en0","ip":"192.168.1.4","network":"192.168.1.0/24"}]):
            run.return_value.returncode=0
            self.assertTrue(discovery._ping("192.168.1.4"))
            self.assertEqual(run.call_args.args[0],["/sbin/ping","-c","1","-W","350","192.168.1.4"])
            run.return_value.stdout="? (192.168.1.5) at ab:cd:ef:aa:bb:cc on en0"
            rows=discovery.neighbors("192.168.1.4","192.168.1.0/24")
            self.assertEqual(run.call_args.args[0],["/usr/sbin/arp","-an"])
            self.assertEqual(rows[0]["ip"],"192.168.1.5")
            self.assertFalse(rows[0]["eligible"])
    def test_visibility(self):
        e=Engine.__new__(Engine);e.previews=[];e.active_container=None
        self.assertTrue(e.is_visible(".root.live.video"))
        e.set_active_container(".root.live")
        self.assertTrue(e.is_visible(".root.live.video"))
        self.assertFalse(e.is_visible(".root.live_else.video"))
    def test_diagnostic_no_devices(self):
        e=MagicMock();e.version="3.0.21";e.backend="test";e.instance=True
        root=MagicMock();root.tk.call.return_value="8.6.14"
        with tempfile.TemporaryDirectory() as d:
            report=diagnostics(e,root,d)
        self.assertIn("3.0.21",report)
        self.assertNotIn("rtsp://",report)
        self.assertNotIn(d,report)

@unittest.skipUnless(importlib.util.find_spec("PIL"),"Pillow macOS önizlemesi için gereklidir")
class MacFrames(unittest.TestCase):
    def test_dynamic_buffer_and_rgb(self):
        from mac_video import FrameBuffer,dimensions
        self.assertEqual(dimensions(1920,1080,960,540),(960,540,3840,544))
        self.assertEqual(dimensions(640,480,960,540),(640,480,2560,480))
        f=FrameBuffer(960,540)
        chroma=C.create_string_buffer(b"ABCD");w=C.c_uint(1920);h=C.c_uint(1080);pitch=C.c_uint();lines=C.c_uint();opaque=C.c_void_p()
        fmt,cleanup,lock,unlock,display=f.callbacks
        self.assertEqual(fmt(C.byref(opaque),chroma,C.byref(w),C.byref(h),C.byref(pitch),C.byref(lines)),1)
        self.assertEqual(chroma.raw[:4],b"RV32")
        self.assertEqual(f.address%32,0)
        planes=(C.c_void_p*1)();picture=lock(None,planes)
        C.memset(planes[0],0,pitch.value*lines.value)
        C.memmove(planes[0],bytes([0,0,255,0]),4)
        unlock(None,picture,planes)
        self.assertEqual(f.image(f.latest).getpixel((0,0)),(255,0,0))
        previous=f.latest
        f.visible=False;f.last=0;unlock(None,picture,planes)
        self.assertIs(f.latest,previous)
        cleanup(None);self.assertIsNone(f.buffer)
