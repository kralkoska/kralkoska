import copy, sys, tempfile, unittest
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model import Vault,blank_device,empty_data,encrypt,decrypt,read_smartpss
from advanced import *

def device():
    d=blank_device();d.update(name="Example NVR",host="192.0.2.10",username="operator",password="test-secret",channels=16)
    return d

class AdvancedTests(unittest.TestCase):
    def test_v10_vault_migration(self):
        d=device();data=empty_data();data["devices"].append(d)
        data["views"][0]["cells"]["0"]={"id":d["id"],"channel":3,"stream":1}
        old=encrypt(data,"master-password")
        migrated=upgrade_data(decrypt(old,"master-password"))
        self.assertEqual(migrated["devices"][0]["password"],"test-secret")
        self.assertEqual(migrated["views"][0]["cells"]["0"]["channel"],3)
        self.assertEqual(migrated["schema_revision"],3)
        self.assertEqual(upgrade_data(migrated),migrated)
    def test_favorites_and_names(self):
        data=empty_data();data["devices"]=[device()];upgrade_data(data);d=data["devices"][0]
        d["favorite_channels"]=[1,3,3,99];d["channel_names"]={"3":"Giriş"}
        validate_extension(d);self.assertEqual(d["favorite_channels"],[1,3]);self.assertEqual(channel_title(d,3),"Giriş")
    def test_custom_path(self):
        d=device();d["live_path"]="/stream/{channel}/{subtype}"
        self.assertTrue(rtsp_url(d,3,1).endswith("/stream/3/1"))
        for path in ("//other.test/path","http://other.test/path","/path\r\n","/a/{x}","/user@host","/a#frag"):
            with self.assertRaises(ValueError):validate_live_path(path)
    def test_archive_ranges(self):
        d=device();u=urlsplit(archive_url(d,3,"2026-01-01 10:00:00","2026-01-01 11:00:00"));p=parse_qs(u.query)
        self.assertEqual(u.path,"/cam/playback");self.assertEqual(p["starttime"],["2026_01_01_10_00_00"])
        d["archive_mode"]=ARCHIVE_MODES[1]
        u=urlsplit(archive_url(d,3,"2026-01-01 10:00:00","2026-01-01 11:00:00"));self.assertEqual(u.path,"/rtsp/playback");self.assertEqual(parse_qs(u.query)["localtime"],["true"])
        with self.assertRaises(ValueError):archive_url(d,3,"2026-01-01 10:00:00","2026-01-03 11:00:00")
        with self.assertRaises(ValueError):archive_url(d,3,"2026-01-01 12:00:00","2026-01-01 11:00:00")
        with self.assertRaises(ValueError):archive_url(d,99,"2026-01-01 10:00:00","2026-01-01 11:00:00")
    def test_web_and_ptz(self):
        d=device();u=web_url(d);self.assertEqual(u,"https://192.0.2.10:443/");self.assertNotIn("test-secret",u)
        p=parse_qs(urlsplit(ptz_preset_url(d,4,2,0)).query);self.assertEqual(p["channel"],["3"]);self.assertEqual(p["code"],["GotoPreset"])
        with self.assertRaises(ValueError):ptz_preset_url(d,4,0)
        d["method"]="SN / P2P"
        with self.assertRaises(ValueError):web_url(d)
    def test_event_retention_and_record_library(self):
        data=empty_data()
        for i in range(EVENT_LIMIT+1):add_event(data,"Bağlantı","Example",str(i))
        self.assertEqual(len(data["events"]),EVENT_LIMIT);self.assertEqual(data["events"][0]["detail"],"1")
        with tempfile.TemporaryDirectory() as t:
            p=safe_record_path(t,1);self.assertEqual(p.suffix,".ts");self.assertFalse(p.exists())
            p.write_bytes(b"x");(Path(t)/"ignore.txt").write_text("a")
            self.assertEqual(list_recordings(t)[0][0],p)
            with self.assertRaises(ValueError):safe_record_path(Path(t)/"bad{dir}",1)
    def test_probe_mocked(self):
        with patch("advanced.socket.create_connection") as c:
            c.return_value.__enter__.return_value=None
            self.assertEqual(probe_port("192.0.2.1",554)[0],"Port açık")
            c.side_effect=OSError()
            self.assertEqual(probe_port("192.0.2.1",554),("Ulaşılamadı",None))
    def test_real_xml_format_synthetic(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"input.xml";p.write_text('<DeviceManager version="2.0"><Device name="X" domain="192.0.2.1" connect="0" port="37777" username="a" password="opaque"/></DeviceManager>')
            data=empty_data();data["devices"]=read_smartpss(p);upgrade_data(data)
            self.assertEqual(data["devices"][0]["password"],"");self.assertEqual(data["devices"][0]["favorite_channels"],[])
if __name__=="__main__":unittest.main()
