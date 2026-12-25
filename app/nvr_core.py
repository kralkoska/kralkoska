"""NVR scheduler, local archive index and retention. No arbitrary file deletion."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timedelta
from dataclasses import dataclass
from collections import defaultdict
import os,re,time,sqlite3,shutil,uuid

DEFAULT_NVR={"folder":"","reserve_gb":2,"max_gb":100,"retention_days":30,"cleanup":False,"segment_minutes":15}
def normalize_config(data):
    cfg=data.setdefault("nvr",dict(DEFAULT_NVR))
    if not isinstance(cfg,dict):raise ValueError("NVR yapılandırması geçersiz.")
    for k,v in DEFAULT_NVR.items():cfg.setdefault(k,v)
    if not isinstance(cfg["folder"],str) or type(cfg["cleanup"]) is not bool:raise ValueError("NVR ayarı geçersiz.")
    for k,low,high in (("reserve_gb",1,100000),("max_gb",1,100000),("retention_days",1,3650),("segment_minutes",1,120)):
        if type(cfg[k]) is not int or not low<=cfg[k]<=high:raise ValueError("NVR sayısal ayarı geçersiz.")
    data.setdefault("nvr_jobs",[]);data.setdefault("ptz_tours",[])
    ids={d["id"]:d for d in data["devices"]}
    if not isinstance(data["nvr_jobs"],list) or not isinstance(data["ptz_tours"],list):raise ValueError("Plan listesi geçersiz.")
    seen=set(); channels=set()
    for j in data["nvr_jobs"]:
        validate_job(j,ids)
        if j["id"] in seen or (j["device"],j["channel"]) in channels:raise ValueError("Yinelenen NVR planı.")
        seen.add(j["id"]);channels.add((j["device"],j["channel"]))
    seen=set()
    for t in data["ptz_tours"]:
        validate_tour(t,ids)
        if t["id"] in seen:raise ValueError("Yinelenen PTZ turu.")
        seen.add(t["id"])
    return data
def parse_hhmm(s):
    if not isinstance(s,str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",s):raise ValueError("Saat HH:MM biçiminde olmalı.")
    h,m=map(int,s.split(":"));return h*60+m
def validate_schedule(j):
    if j.get("mode") not in ("24/7","Planlı"):raise ValueError("Plan türü geçersiz.")
    if not isinstance(j.get("days"),list) or not j["days"] or not all(type(x) is int and 0<=x<=6 for x in j["days"]):raise ValueError("Haftanın günlerini seçin.")
    parse_hhmm(j.get("start"));parse_hhmm(j.get("end"))
    if j["mode"]=="Planlı" and j["start"]==j["end"]:raise ValueError("Başlangıç ve bitiş aynı olamaz; 24/7 seçin.")
def validate_job(j,devices):
    if not isinstance(j,dict) or not all(isinstance(j.get(x),str) and j[x] for x in ("id","device","name")):raise ValueError("Kayıt planı geçersiz.")
    if not re.fullmatch(r"[0-9a-f]{32}",j["id"]):raise ValueError("Plan kimliği geçersiz.")
    d=devices.get(j["device"])
    if not d or type(j.get("channel")) is not int or not 1<=j["channel"]<=d["channels"]:raise ValueError("Kayıt planı kanalı geçersiz.")
    if j.get("stream") not in (0,1) or type(j.get("enabled")) is not bool:raise ValueError("Kayıt akışı geçersiz.")
    validate_schedule(j);return j
def validate_tour(t,devices):
    if not isinstance(t,dict) or not all(isinstance(t.get(k),str) and t[k] for k in ("id","device","name","profile")):raise ValueError("PTZ turu geçersiz.")
    if t["device"] not in devices or not re.fullmatch(r"[0-9a-f]{32}",t["id"]):raise ValueError("PTZ cihazı veya kimliği geçersiz.")
    if type(t.get("enabled")) is not bool:raise ValueError("PTZ durum alanı geçersiz.")
    steps=t.get("steps")
    if not isinstance(steps,list) or not steps:raise ValueError("En az bir ön ayar ekleyin.")
    for s in steps:
        if not isinstance(s,dict) or not isinstance(s.get("preset"),str) or not s["preset"] or not isinstance(s.get("name"),str) or type(s.get("dwell")) is not int or not 5<=s["dwell"]<=3600:raise ValueError("PTZ adımı geçersiz; bekleme 5–3600 saniye.")
    validate_schedule(t);return t
def schedule_active(j,now):
    if not j["enabled"]:return False
    if j["mode"]=="24/7":return True
    m=now.hour*60+now.minute; start,end=parse_hhmm(j["start"]),parse_hhmm(j["end"]);day=now.weekday()
    if start<end:return day in j["days"] and start<=m<end
    return (day in j["days"] and m>=start) or ((day-1)%7 in j["days"] and m<end)
def new_job(device,channel,stream,mode,days,start,end):
    return dict(id=uuid.uuid4().hex,device=device["id"],name=f"{device['name']} / K{channel}",channel=channel,stream=stream,mode=mode,days=days,start=start,end=end,enabled=True)
def managed_root(path):
    p=Path(path).expanduser().resolve()
    if any(c in str(p) for c in ("'","\"","{","}",",","\n","\r","=","#",";","|")):raise ValueError("NVR arşiv yolu VLC için uygun değil.")
    p.mkdir(parents=True,exist_ok=True);return p
NAME_RE=re.compile(r"^ZGNVR_[0-9a-f]{32}_\d{8}_\d{6}_[0-9a-f]{8}\.ts$")
class Index:
    def __init__(self,root):
        self.root=managed_root(root);dbpath=self.root/"zegan_nvr_index.sqlite3"
        if dbpath.is_symlink():raise ValueError("NVR indeks yolu sembolik bağlantı olamaz.")
        self.db=sqlite3.connect(dbpath)
        self.db.row_factory=sqlite3.Row
        self.db.execute("CREATE TABLE IF NOT EXISTS segments(name TEXT PRIMARY KEY, job TEXT, device TEXT, channel INTEGER,start REAL,end REAL,size INTEGER,state TEXT)")
        self.db.commit()
        # Recover interrupted sessions, never label unknown video as completed.
        pending=self.db.execute("SELECT name FROM segments WHERE state='recording'").fetchall()
        for r in pending:
            p=self.safe_path(r["name"]);size=p.stat().st_size if p and p.exists() else 0
            self.db.execute("UPDATE segments SET end=?,size=?,state='interrupted' WHERE name=?",(time.time(),size,r["name"]))
        self.db.commit()
    def safe_path(self,name):
        if not isinstance(name,str) or not NAME_RE.fullmatch(name):return None
        p=self.root/name
        if p.is_symlink() or p.resolve().parent!=self.root:return None
        return p
    def create(self,job,device,now):
        name="ZGNVR_"+job["id"]+"_"+now.strftime("%Y%m%d_%H%M%S")+"_"+uuid.uuid4().hex[:8]+".ts"
        p=self.safe_path(name)
        if p is None:raise ValueError("NVR dosya yolu geçersiz.")
        self.db.execute("INSERT INTO segments VALUES(?,?,?,?,?,?,?,?)",(name,job["id"],device["name"],job["channel"],now.timestamp(),None,0,"recording"));self.db.commit();return p
    def close_segment(self,path,state):
        p=self.safe_path(path.name)
        if not p:return
        size=p.stat().st_size if p.exists() else 0
        self.db.execute("UPDATE segments SET end=?,size=?,state=? WHERE name=?",(time.time(),size,state if size else "empty",p.name));self.db.commit()
    def query(self,start=None,end=None,search=""):
        sql="SELECT * FROM segments WHERE state<>'recording'"; args=[]
        if start is not None:sql+=" AND coalesce(end,start)>=?";args.append(start)
        if end is not None:sql+=" AND start<=?";args.append(end)
        if search:sql+=" AND (device LIKE ? OR CAST(channel AS TEXT)=?)";args.extend(("%"+search+"%",search))
        return self.db.execute(sql+" ORDER BY start DESC LIMIT 2000",args).fetchall()
    def total(self):
        return int(self.db.execute("SELECT coalesce(sum(size),0) FROM segments WHERE state<>'recording'").fetchone()[0])
    def cleanup(self,limit_bytes,retain_days,reserve_bytes,now=None):
        """Delete only app-indexed segments and only when opt-in called by manager."""
        now=time.time() if now is None else now;total=self.total();count=0
        rows=self.db.execute("SELECT name,start,size FROM segments WHERE state<>'recording' ORDER BY start").fetchall()
        for r in rows:
            if r["start"]>=now-retain_days*86400 and total<=limit_bytes and shutil.disk_usage(self.root).free>=reserve_bytes:break
            p=self.safe_path(r["name"])
            if p is None:continue
            try:
                if p.exists():p.unlink()
                self.db.execute("DELETE FROM segments WHERE name=?",(r["name"],));total-=r["size"];count+=1
            except OSError:continue
        self.db.commit();return count
    def close(self):self.db.close()

class NVR:
    def __init__(self,engine,lookup,uri_for,notify,index_factory=Index):
        self.engine=engine;self.lookup=lookup;self.uri_for=uri_for;self.notify=notify;self.index_factory=index_factory
        self.index=None;self.active={};self.retry={};self.backoff={};self.failures={};self.status={};self.running=False;self.cfg=None;self.last_cleanup=0;self.storage_state=""
    def start(self,cfg,default_path):
        if self.running:return
        root=Path(cfg["folder"] or default_path)/"ZeganNVR"
        self.index=self.index_factory(root);self.cfg=dict(cfg);self.running=True;self.last_cleanup=0;self.storage_state=""
    def stop_one(self,id,state="complete"):
        rec=self.active.pop(id,None)
        if not rec:return
        self.engine.stop(rec["player"]);self.index.close_segment(rec["path"],state)
    def stop(self):
        for id in list(self.active):
            try:self.stop_one(id,"complete")
            except Exception:pass
        if self.index:
            try:self.index.close()
            except Exception:pass
        self.index=None;self.running=False;self.retry.clear();self.backoff.clear();self.failures.clear();self.status.clear()
    def _fail(self,j,mono,reason):
        id=j["id"];self.status[id]=reason
        self.failures[id]=self.failures.get(id,0)+1
        if self.failures[id]>=3:
            self.status[id]="Hata — NVR motorunu yeniden başlatın";self.retry[id]=float("inf");self.notify("NVR",j["name"],reason+"; üç hatadan sonra duraklatıldı.");return
        delay=min(300,max(10,self.backoff.get(id,5)*2));self.backoff[id]=delay;self.retry[id]=mono+delay
        self.notify("NVR",j["name"],reason+f"; {delay} sn sonra yeniden denenecek.")
    def tick(self,jobs,now=None,mono=None):
        if not self.running:return
        now=now or datetime.now();mono=time.monotonic() if mono is None else mono
        cfg=self.cfg; eligible={j["id"]:j for j in jobs if schedule_active(j,now)}
        for id in list(self.active):
            if id not in eligible:self.stop_one(id);self.status[id]="Plan dışı"
        for id in list(self.status):
            if id not in eligible:self.status[id]="Plan dışı"
        reserve=cfg["reserve_gb"]*1024**3;limit=cfg["max_gb"]*1024**3
        # Estimate active bytes separately because index stores finalized size values.
        def active_bytes():
            size=0
            for rec in self.active.values():
                try:size+=rec["path"].stat().st_size
                except OSError:pass
            return size
        if mono-self.last_cleanup>=30 or self.last_cleanup==0:
            self.last_cleanup=mono
            if cfg["cleanup"]:
                count=self.index.cleanup(max(0,limit-active_bytes()),cfg["retention_days"],reserve)
                if count:self.notify("NVR","Disk",f"{count} yönetilen eski bölüm silindi.")
        free=shutil.disk_usage(self.index.root).free
        if free<reserve or self.index.total()+active_bytes()>=limit:
            for id in list(self.active):self.stop_one(id,"disk_limit")
            for id in eligible:self.status[id]="Disk sınırı"
            if self.storage_state!="Disk sınırı":self.notify("NVR","Disk","Kayıt disk sınırı nedeniyle durdu.")
            self.storage_state="Disk sınırı";return
        self.storage_state="Hazır"
        for id,j in eligible.items():
            rec=self.active.get(id)
            if rec:
                try:
                    size=rec["path"].stat().st_size if rec["path"].exists() else 0
                    st=str(rec["player"].get_state()).split(".")[-1]
                    if size>0:
                        self.status[id]="Kayıt alıyor";self.backoff[id]=5;self.failures[id]=0
                        if size!=rec["last_size"]:rec["last_size"]=size;rec["last_data"]=mono
                    if st in ("Error","Ended","Stopped") or mono-rec["last_data"]>45:
                        self.stop_one(id,"interrupted");self._fail(j,mono,"Yayın kesildi/veri yok");continue
                    if mono-rec["start"]>=cfg["segment_minutes"]*60:
                        self.stop_one(id,"complete");rec=None
                    else:continue
                except Exception:
                    self.stop_one(id,"interrupted");self._fail(j,mono,"Kayıt oturumu hatası");continue
            if mono<self.retry.get(id,0):continue
            d=self.lookup(j["device"]);path=None
            try:
                if not d:raise ValueError("Cihaz bulunamadı.")
                uri=self.uri_for(d,j["channel"],j["stream"]);path=self.index.create(j,d,now);p=self.engine.record(uri,path)
                self.active[id]={"player":p,"path":path,"start":mono,"last_data":mono,"last_size":0}
                self.status[id]="Bağlanıyor";self.retry.pop(id,None)
            except Exception:
                if path:self.index.close_segment(path,"interrupted")
                self._fail(j,mono,"Kayıt başlatılamadı")
