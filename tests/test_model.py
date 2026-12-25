import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model import *
from xml.etree.ElementTree import ParseError
from urllib.parse import urlsplit, unquote

def device(i=1):
    d=blank_device(); d.update(name=f"Cihaz {i}",host=f"recorder-{i}.example.test",username="operator",password="my-authorized-pass#1",channels=4)
    return d

class ModelTests(unittest.TestCase):
    def test_import_and_no_decryption(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"device.xml"
            xml='<DeviceManager version="2.0"><Device name="Kayıt 1" domain="192.0.2.15" port="37779" username="operator" password="OPAQUE_SHOULD_NOT_ENTER_VAULT" protocol="1" connect="0"/><Device name="SN 2" domain="DEMO123456" port="37777" username="operator" password="OTHER" protocol="1" connect="19"/></DeviceManager>'
            p.write_text(xml,encoding="utf-8")
            a=read_smartpss(p)
            self.assertEqual(len(a),2);self.assertEqual(a[0]["method"],"IP / DNS");self.assertEqual(a[0]["sdk_port"],37779);self.assertEqual(a[0]["rtsp_port"],554)
            self.assertEqual(a[1]["method"],"SN / P2P"); self.assertEqual(a[1]["serial"],"DEMO123456")
            self.assertTrue(all(x["password"]=="" for x in a));self.assertNotIn("OPAQUE",str(a));self.assertEqual(p.read_text(encoding="utf-8"),xml)
            dest=[];self.assertEqual(merge_devices(dest,a),(2,0));self.assertEqual(merge_devices(dest,read_smartpss(p)),(0,2))
    def test_vault_and_backup(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"vault.zgv"; b=Path(t)/"backup.zgv"; passphrase="testing-master-012"
            v=Vault.create(p,passphrase); v.data["devices"].append(device()); v.save()
            self.assertNotIn(b"my-authorized-pass",p.read_bytes())
            self.assertNotIn(b"recorder-",p.read_bytes())
            self.assertEqual(Vault.open(p,passphrase).data,v.data)
            v.backup(b); self.assertEqual(Vault.open(b,passphrase).data,v.data)
            with self.assertRaises(VaultError):Vault.open(b,"not-the-password")
            with self.assertRaises(VaultError):Vault.create(p,passphrase)
            raw=bytearray(b.read_bytes()); raw[-1]^=1
            with self.assertRaises(VaultError):decrypt(bytes(raw),passphrase)
    def test_scale(self):
        ds=[device(i) for i in range(1,3001)]; store=[]; self.assertEqual(merge_devices(store,ds),(3000,0)); self.assertEqual(sum(x["channels"] for x in store),12000)
        data=empty_data();data["devices"]=store
        self.assertEqual(len(decrypt(encrypt(data,"testing-master-012"),"testing-master-012")["devices"]),3000)
    def test_url_and_no_serial_playback(self):
        d=device(); d["username"]="user@domain";d["host"]="2001:db8::1"
        result=urlsplit(stream_url(d,3,1));self.assertEqual(result.hostname,"2001:db8::1")
        self.assertEqual(unquote(result.username),"user@domain"); self.assertEqual(unquote(result.password),d["password"])
        self.assertIn("channel=3&subtype=1",result.query)
        with self.assertRaises(ValueError):stream_url(d,5,0)
        d["method"]="SN / P2P"
        with self.assertRaises(ValueError):stream_url(d,1,0)
    def test_export_csv_and_formula(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"inventory.csv"; d=device();d["name"]="=1+2"
            export_csv(p,[d]); s=p.read_text(encoding="utf-8-sig")
            self.assertIn("'=1+2",s);self.assertNotIn(d["password"],s)
    def test_xml_reject(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"bad.xml";p.write_text('<!DOCTYPE foo [<!ENTITY x "bad">]><DeviceManager version="2.0"/>')
            with self.assertRaises(ValueError):read_smartpss(p)
    def test_invalid_host(self):
        for host in ("http://test.com","foo/bar","a@b.com","host:554"):
            with self.assertRaises(ValueError):clean_host(host)
if __name__=="__main__":unittest.main()
