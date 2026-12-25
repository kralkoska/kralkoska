"""Operator-armed, scheduled ONVIF preset tours. No continuous movement commands."""
from __future__ import annotations
import threading,queue,time,copy
from datetime import datetime
from nvr_core import schedule_active
from onvif_client import Client
class Tours:
    def __init__(self,lookup,notify,client_factory=Client):
        self.lookup=lookup;self.notify=notify;self.client_factory=client_factory;self.running=False;self.states={};self.results=queue.Queue();self.epoch=0
    def start(self):
        if not self.running:self.running=True;self.epoch+=1;self.states={}
    def stop(self):
        self.running=False;self.epoch+=1;self.states.clear()
    def tick(self,tours,now=None,mono=None):
        if not self.running:return
        now=now or datetime.now();mono=time.monotonic() if mono is None else mono
        while True:
            try:epoch,id,ok,dwell=self.results.get_nowait()
            except queue.Empty:break
            if epoch!=self.epoch or id not in self.states:continue
            s=self.states[id];s["busy"]=False
            if ok:s["status"]="Bekliyor";s["due"]=mono+dwell;s["index"]+=1
            else:s["status"]="Hata — yeniden başlatın";s["failed"]=True;self.notify("PTZ turu",s["name"],"Ön ayar doğrulanamadı; otomatik tur duraklatıldı.")
        active=[t for t in tours if schedule_active(t,now)];used=set()
        for t in active:
            id=t["id"];key=(t["device"],t["profile"])
            if key in used:continue
            used.add(key)
            s=self.states.setdefault(id,{"index":0,"busy":False,"due":0,"failed":False,"status":"Hazır","name":t["name"]})
            if s["busy"] or s["failed"] or mono<s["due"]:continue
            d=self.lookup(t["device"])
            if not d or d["method"]!="IP / DNS":s["status"]="IP/DNS gerekli";continue
            step=t["steps"][s["index"]%len(t["steps"])]
            epoch=self.epoch;s["status"]="Ön ayar çağrılıyor";s["busy"]=True
            snap=copy.deepcopy(d);profile=t["profile"];preset=step["preset"];dwell=step["dwell"]
            def worker(id=id,epoch=epoch,snap=snap,profile=profile,preset=preset,dwell=dwell):
                try:ok=bool(self.client_factory(snap).goto(profile,preset))
                except Exception:ok=False
                self.results.put((epoch,id,ok,dwell))
            threading.Thread(target=worker,daemon=True).start()
        ids={t["id"] for t in active}
        for id,s in list(self.states.items()):
            if id not in ids and not s["busy"]:self.states.pop(id,None)
