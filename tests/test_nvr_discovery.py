import sys,unittest,tempfile,time,copy
from pathlib import Path
from datetime import datetime,timedelta
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch,MagicMock
from collections import namedtuple
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model import empty_data,blank_device
from advanced import upgrade_data,rtsp_url,archive_url
from discovery import classify,parse_probe,validate_scope
from nvr_core import *
from onvif_client import make_envelope,device_endpoint,origin,Client
from tour_core import Tours
def d():
    v=blank_device();v.update(name="Demo",host="192.168.1.20",username="operator",password="authorized_test_secret",channels=16)
    data=empty_data();data["devices"]=[v];upgrade_data(data);return v
class FakePlayer:
    def get_state(self):return "Playing"
class FakeEngine:
    def __init__(self):self.started=[];self.stopped=[]
    def record(self,uri,path):
        path.write_bytes(b"demo-test-video-bytes");p=FakePlayer();self.started.append((p,path,uri));return p
    def stop(self,p):self.stopped.append(p)

class NVRTests(unittest.TestCase):
    def test_brand_profiles(self):
        x=d();self.assertTrue(rtsp_url(x,2,1).endswith("channel=2&subtype=1"))
        x["brand"]="Hikvision";self.assertTrue(rtsp_url(x,2,1).endswith("/Streaming/Channels/202"))
        h=urlsplit(archive_url(x,2,"2026-01-01 10:00:00","2026-01-01 11:00:00","UTC"))
        self.assertEqual(h.path,"/Streaming/tracks/201");self.assertEqual(parse_qs(h.query)["starttime"],["20260101t100000z"])
        x["brand"]="Uniview";self.assertTrue(rtsp_url(x,2,1).endswith("/unicast/c2/s1/live"))
        u=urlsplit(archive_url(x,2,"2026-01-01 10:00:00","2026-01-01 11:00:00","UTC"))
        self.assertRegex(u.path,r"^/c2/b\d+/e\d+/replay/$")
        x["device_kind"]="Kamera";self.assertTrue(rtsp_url(x,1,0).endswith("/media/video1"))
        with self.assertRaises(ValueError):rtsp_url(x,2,0)
        x["brand"]="Genel RTSP"
        with self.assertRaises(ValueError):rtsp_url(x,1,0)
        x["live_path"]="/custom/{channel}/{subtype}"
        self.assertTrue(rtsp_url(x,3,0).endswith("/custom/3/0"))
    def test_discovery_filter(self):
        raw=b'<Envelope xmlns:d="urn:test"><d:ProbeMatches><d:ProbeMatch><d:Types>dn:NetworkVideoTransmitter</d:Types><d:Scopes>onvif://www.onvif.org/type/video_encoder onvif://www.onvif.org/hardware/Hikvision</d:Scopes><d:XAddrs>http://192.168.1.20/onvif/device_service</d:XAddrs></d:ProbeMatch></d:ProbeMatches></Envelope>'
        rows=parse_probe(raw,"192.168.1.20","192.168.1.0/24");self.assertTrue(rows[0]["eligible"]);self.assertEqual(rows[0]["brand"],"Hikvision")
        self.assertFalse(parse_probe(raw.replace(b"192.168.1.20",b"192.168.1.99"),"192.168.1.20","192.168.1.0/24")[0]["eligible"])
        self.assertEqual(parse_probe(raw,"192.168.2.20","192.168.1.0/24"),[])
        self.assertEqual(classify("printer:PrintDevice",""),"Diğer / WSD")
        self.assertEqual(classify("dn:NetworkVideoStorage","onvif://www.onvif.org/type/network_video_storage"),"Kayıt cihazı")
    def test_scope_limits(self):
        ads=[{"name":"LAN","ip":"192.168.1.2","network":"192.168.0.0/16"}]
        self.assertEqual(str(validate_scope("192.168.1.2","192.168.1.0/24",True,ads)),"192.168.1.0/24")
        for invalid,active in (("192.168.0.0/16",True),("8.8.8.0/24",False),("10.0.0.0/24",False)):
            with self.assertRaises(ValueError):validate_scope("192.168.1.2",invalid,active,ads)
    def test_schedule_weekend_overnight(self):
        x=d();j=new_job(x,1,0,"Planlı",[0],"22:00","06:00")
        self.assertTrue(schedule_active(j,datetime(2026,12,21,22,1)))
        self.assertTrue(schedule_active(j,datetime(2026,12,22,5,59)))
        self.assertFalse(schedule_active(j,datetime(2026,12,22,6,0)))
        self.assertFalse(schedule_active(j,datetime(2026,12,22,22,1)))
    def test_start_segment_rotate_stop_and_search(self):
        x=d();j=new_job(x,1,0,"24/7",list(range(7)),"00:00","23:59");e=FakeEngine();logs=[];cfg=dict(DEFAULT_NVR,segment_minutes=1)
        Disk=namedtuple("Disk","total used free")
        with tempfile.TemporaryDirectory() as t,patch("nvr_core.shutil.disk_usage",return_value=Disk(100*1024**3,1,99*1024**3)):
            n=NVR(e,lambda _:x,rtsp_url,lambda *a:logs.append(a));n.start(cfg,t)
            now=datetime.now();n.tick([j],now,100);self.assertEqual(len(n.active),1)
            n.tick([j],now+timedelta(seconds=61),161)
            self.assertEqual(len(e.started),2);self.assertEqual(len(e.stopped),1);self.assertEqual(len(n.index.query()),1)
            j["enabled"]=False;n.tick([j],now+timedelta(seconds=62),162)
            self.assertEqual(len(n.active),0);self.assertEqual(len(n.index.query(search="Demo")),2)
            n.stop();self.assertFalse(n.running)
    def test_retention_only_own_indexed_segments(self):
        x=d();j=new_job(x,1,0,"24/7",[0],"00:00","23:59")
        Disk=namedtuple("Disk","total used free")
        with tempfile.TemporaryDirectory() as t,patch("nvr_core.shutil.disk_usage",return_value=Disk(100*1024**3,1,99*1024**3)):
            idx=Index(t);p=idx.create(j,x,datetime.now()-timedelta(days=10));p.write_bytes(b"x"*30);idx.close_segment(p,"complete")
            unknown=Path(t)/"user-video.ts";unknown.write_bytes(b"keep")
            fake=Path(t)/("ZGNVR_"+j["id"]+"_20260101_000000_deadbeef.ts");fake.write_bytes(b"keep too")
            self.assertEqual(idx.cleanup(0,1,1),1)
            self.assertFalse(p.exists());self.assertTrue(unknown.exists());self.assertTrue(fake.exists());idx.close()
    def test_onvif_envelope_safety(self):
        x=d();url=device_endpoint(x);raw=make_envelope(url,"urn:test","GetProfiles",x["username"],x["password"],nonce=b"01234567890123456789",created="2026-01-01T00:00:00Z")
        self.assertNotIn(x["password"].encode(),raw);self.assertIn(b"PasswordDigest",raw);ET.fromstring(raw)
        cli=Client(x)
        with self.assertRaises(ValueError):cli.call("https://192.168.1.99:443/onvif/ptz","urn:test","GetPresets")
    def test_ptz_tour_mock(self):
        x=d();events=[]
        class FakeClient:
            def __init__(self,d):pass
            def goto(self,profile,preset):return True
        t=dict(id=uuid.uuid4().hex,device=x["id"],name="T",profile="P",enabled=True,steps=[{"preset":"preset1","name":"A","dwell":5}],mode="24/7",days=[0],start="00:00",end="23:59")
        validate_tour(t,{x["id"]:x})
        tour=Tours(lambda _:x,lambda *a:events.append(a),FakeClient);tour.start();tour.tick([t],datetime.now(),100)
        for _ in range(20):
            if not tour.results.empty():break
            time.sleep(.01)
        tour.tick([t],datetime.now(),101)
        self.assertEqual(tour.states[t["id"]]["status"],"Bekliyor");tour.stop();self.assertFalse(tour.running)
if __name__=="__main__":unittest.main()
