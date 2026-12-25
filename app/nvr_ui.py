"""NVR, network discovery and PTZ-tour screens for the Zegan desktop app."""
from __future__ import annotations
from platform_support import UI_FONT, IS_MAC, VERSION, TAB_CLOSE
import tkinter as tk
from tkinter import ttk,messagebox as mb,filedialog as fd,simpledialog as sd
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from threading import Thread,Event
import queue,copy,time,uuid,shutil,ipaddress
from model import blank_device,merge_devices,validate_device
from advanced import BRANDS,DEVICE_KINDS,DEFAULTS,upgrade_data,rtsp_url
from discovery import list_adapters,validate_scope,scan,vendor_hint
from onvif_client import Client
from nvr_core import NVR,Index,normalize_config,new_job,validate_job,validate_tour,parse_hhmm,DEFAULT_NVR
from tour_core import Tours

PANEL="#ffffff";BG="#edf2f7";TEXT="#17334b";MUTED="#60778b";ACC="#0078ad";BORDER="#d4e0e9";GOOD="#15835d";WARN="#b7791f"
def lab(p,s="",**kw):return tk.Label(p,text=s,bg=kw.pop("bg",PANEL),fg=kw.pop("fg",TEXT),font=kw.pop("font",(UI_FONT,10)),**kw)
def button(p,s,cmd,primary=False):return tk.Button(p,text=s,command=cmd,bg=ACC if primary else PANEL,fg=TEXT if IS_MAC else ("white" if primary else TEXT),activebackground="#dcecf6",relief="flat",bd=0,padx=10,pady=7,font=(UI_FONT,10,"bold"),cursor="hand2")
def table(p,cols,height=10):
    wrap=tk.Frame(p,bg=PANEL);wrap.pack(fill="both",expand=True)
    t=ttk.Treeview(wrap,columns=[c[0] for c in cols],show="headings",height=height,selectmode="extended")
    for k,title,width in cols:t.heading(k,text=title);t.column(k,width=width,minwidth=50)
    y=ttk.Scrollbar(wrap,command=t.yview);x=ttk.Scrollbar(wrap,orient="horizontal",command=t.xview);t.configure(yscrollcommand=y.set,xscrollcommand=x.set);y.pack(side="right",fill="y");x.pack(side="bottom",fill="x");t.pack(fill="both",expand=True)
    return t
def groups_schedule(parent,values=None):
    values=values or dict(mode="24/7",days=list(range(7)),start="00:00",end="23:59")
    panel=tk.Frame(parent,bg=PANEL);panel.pack(fill="x",pady=6)
    mode=tk.StringVar(value=values["mode"]);start=tk.StringVar(value=values["start"]);end=tk.StringVar(value=values["end"])
    lab(panel,"Plan türü").grid(row=0,column=0,sticky="w");ttk.Combobox(panel,textvariable=mode,values=("24/7","Planlı"),state="readonly",width=14).grid(row=0,column=1,sticky="w",padx=5)
    lab(panel,"Başlangıç").grid(row=1,column=0,sticky="w");ttk.Entry(panel,textvariable=start,width=10).grid(row=1,column=1,sticky="w",padx=5,pady=5);lab(panel,"Bitiş").grid(row=1,column=2,sticky="w");ttk.Entry(panel,textvariable=end,width=10).grid(row=1,column=3,sticky="w",padx=5)
    days=[tk.BooleanVar(value=i in values["days"]) for i in range(7)]
    row=tk.Frame(panel,bg=PANEL);row.grid(row=2,column=0,columnspan=4,sticky="w",pady=4)
    for i,name in enumerate(("Pzt","Sal","Çar","Per","Cum","Cmt","Paz")):ttk.Checkbutton(row,text=name,variable=days[i]).pack(side="left",padx=2)
    return lambda:dict(mode=mode.get(),days=[i for i,v in enumerate(days) if v.get()],start=start.get(),end=end.get())

def channel_list(text,maximum):
    result=set()
    for token in text.split(","):
        parts=token.strip().split("-")
        if len(parts)==1:a=b=int(parts[0])
        elif len(parts)==2:a,b=map(int,parts)
        else:raise ValueError("Kanal biçimi: 1,3-6 gibi.")
        if a<1 or b<a or b>maximum:raise ValueError(f"Kanal 1–{maximum} aralığında olmalı.")
        result.update(range(a,b+1))
    return sorted(result)

class NvrUI:
    def init_nvr(self,data_path):
        self.nvr_default=Path(data_path)/"NVR"
        self.nvr=NVR(self.engine,self.get_device,rtsp_url,self.log_event)
        self.tours=Tours(self.get_device,self.log_event)
        self.discovery_results=[];self.discover_q=queue.Queue();self.onvif_q=queue.Queue();self.onvif_busy=False;self.scan_cancel=None;self.scanning=False;self.nvr_poll_at=0;self.nvr_refresh_at=0
    def nvr_stop(self):
        if self.nvr.running:
            try:self.nvr.stop()
            except Exception:self.info("NVR motoru kapanırken disk hatası oluştu.")
        self.tours.stop()
        if self.scan_cancel:self.scan_cancel.set()
    def nvr_poll(self):
        now=time.monotonic()
        try:
            while True:
                result=self.discover_q.get_nowait();self.scanning=False
                if result[0]=="ok":
                    self.discovery_results=result[1];self.info(f"{len(self.discovery_results)} aygıt listelendi; yalnızca ONVIF video aygıtları eklenebilir.")
                    if self.has_tab("discover"):self.refresh_discovery()
                else:self.info("Yerel keşif tamamlanamadı; bağdaştırıcıyı ve güvenlik duvarını kontrol edin.")
        except queue.Empty:pass
        try:
            while True:
                did,info,profiles=self.onvif_q.get_nowait();self.onvif_busy=False
                if info is None:self.info("ONVIF doğrulanamadı. Yetki, port, cihaz saati ve sertifikayı kontrol edin.");continue
                d=self.get_device(did)
                if not d:continue
                count=len(profiles);ptz=sum(bool(p.get("ptz")) for p in profiles)
                text=f"Üretici: {info.get('Manufacturer','—')} / Model: {info.get('Model','—')} / Firmware: {info.get('FirmwareVersion','—')}\nMedia1 profili: {count}, PTZ profili: {ptz}"
                self.info("ONVIF cihaz bilgisi doğrulandı.")
                mb.showinfo("ONVIF cihaz bilgisi",text,parent=self.root)
        except queue.Empty:pass
        if now-self.nvr_poll_at>=2:
            self.nvr_poll_at=now
            try:self.nvr.tick(self.vault.data["nvr_jobs"])
            except Exception:
                try:self.nvr.stop()
                except Exception:pass
                self.log_event("NVR","Motor","Disk veya kayıt altyapısı hatası; NVR motoru durduruldu.")
                self.info("NVR motoru durduruldu. Disk ve kayıt ayarlarını kontrol edin.")
            self.tours.tick(self.vault.data["ptz_tours"])
            if self.has_tab("nvr"):self.refresh_nvr()
            if self.has_tab("tours"):self.refresh_tours()
    def verify_onvif(self):
        if self.onvif_busy:self.info("ONVIF doğrulaması çalışıyor.");return
        d=self.selected_device()
        if not d:return
        if d["method"]!="IP / DNS" or not d["username"] or not d["password"]:mb.showwarning("ONVIF","IP/DNS ve bilinen ONVIF kullanıcı/parola bilgileri gerekli.",parent=self.root);return
        if d.get("onvif_scheme")=="http" and not mb.askyesno("ONVIF HTTP","Güvenilir özel ağ/VPN üzerindeki bu cihazda ONVIF doğrulaması yapılsın mı?",parent=self.root):return
        snapshot=copy.deepcopy(d);self.onvif_busy=True
        def run():
            try:
                client=Client(snapshot);info=client.info()
                try:profiles=client.profiles()
                except Exception:profiles=[]
                self.onvif_q.put((snapshot["id"],info,profiles))
            except Exception:self.onvif_q.put((snapshot["id"],None,[]))
        Thread(target=run,daemon=True).start();self.info("Yetkili ONVIF cihaz bilgileri sorgulanıyor.")
    def discover_page(self):
        panel=tk.Frame(self.content,bg=PANEL,padx=13,pady=12);panel.pack(fill="x",pady=(0,10))
        lab(panel,"Yerel ağ bağdaştırıcısı",font=(UI_FONT,12,"bold")).pack(anchor="w")
        try:self.adapters=list_adapters()
        except Exception:self.adapters=[]
        self.adcombo=ttk.Combobox(panel,state="readonly",values=[f"{a['name']} • {a['ip']} • {a['network']}" for a in self.adapters]);self.adcombo.pack(fill="x",pady=6)
        self.scope=tk.StringVar();self.active_scan=tk.BooleanVar(value=False)
        row=tk.Frame(panel,bg=PANEL);row.pack(fill="x")
        lab(row,"CIDR").pack(side="left");ttk.Entry(row,textvariable=self.scope,width=22).pack(side="left",padx=6);ttk.Checkbutton(row,text="ICMP / etkin erişim testi (en çok /24)",variable=self.active_scan).pack(side="left")
        def change(e=None):
            i=self.adcombo.current()
            if i>=0:self.scope.set(self.adapters[i]["network"])
        self.adcombo.bind("<<ComboboxSelected>>",change)
        if self.adapters:self.adcombo.current(0);change()
        row=tk.Frame(panel,bg=PANEL);row.pack(fill="x",pady=(8,0))
        button(row,"Ağı tara",self.start_discovery,True).pack(side="left");button(row,"Durdur",self.cancel_discovery).pack(side="left");button(row,"Seçili video cihazlarını ekle",self.add_discovered).pack(side="right")
        lab(panel,"ONVIF WS-Discovery ve yerel komşu önbelleği. Etkin test yalnızca bağlı özel ağda ve kullanıcı onayıyla çalışır. Türü belirsiz cihazlar eklenmez.",fg=MUTED,wraplength=850,justify="left").pack(anchor="w",pady=(8,0))
        f=tk.Frame(self.content,bg=PANEL);f.pack(fill="both",expand=True);self.discover_table=table(f,[("ip","IP",115),("name","Ad",155),("brand","Marka",120),("kind","Aygıt türü",170),("source","Kaynak",145),("eligible","Eklenebilir",85)])
        self.refresh_discovery()
    def refresh_discovery(self):
        if not self.has_tab("discover"):return
        self.discover_table.delete(*self.discover_table.get_children())
        for i,d in enumerate(self.discovery_results):self.discover_table.insert("","end",iid=str(i),values=(d["ip"],d["name"],d["brand"],d["kind"],d["source"],"Evet" if d["eligible"] else "Hayır"))
    def start_discovery(self):
        if self.scanning:self.info("Keşif zaten çalışıyor.");return
        n=self.adcombo.current()
        if n<0:mb.showwarning("Ağ keşfi","Etkin özel IPv4 bağdaştırıcısı bulunamadı.",parent=self.root);return
        a=self.adapters[n];scope=self.scope.get().strip();active=self.active_scan.get()
        try:net=validate_scope(a["ip"],scope,active)
        except ValueError as ex:mb.showwarning("Tarama aralığı",str(ex),parent=self.root);return
        if not mb.askyesno("Yetkili ağ keşfi",f"{net} yerel ağında aygıt keşfi yapılsın mı? Yalnızca erişim yetkiniz olan ağı tarayın.",parent=self.root):return
        self.scan_cancel=Event();self.scanning=True;token=self.scan_cancel
        def worker():
            try:self.discover_q.put(("ok",scan(a["ip"],str(net),active,token)))
            except Exception:self.discover_q.put(("error",[]))
        Thread(target=worker,daemon=True).start();self.info("Yerel ağ keşfi başladı.")
    def cancel_discovery(self):
        if self.scan_cancel:self.scan_cancel.set();self.info("Keşif durduruluyor.")
    def add_discovered(self):
        selected=[self.discovery_results[int(i)] for i in self.discover_table.selection()]
        eligible=[r for r in selected if r["eligible"]]
        if not eligible:mb.showinfo("Keşif","Eklenebilir ONVIF video aygıtı seçin.",parent=self.root);return
        if not mb.askyesno("Cihazları ekle",f"{len(eligible)} video aygıtı envantere eklensin mi? Kimlik bilgileri otomatik doldurulmaz; aygıt tipi/markası discovery yanıtına dayanır, doğrulayın.",parent=self.root):return
        old=copy.deepcopy(self.devices);incoming=[]
        for r in eligible:
            d=blank_device();p=urlsplit(r["endpoint"])
            d.update(name=r["name"],group="Ağ keşfi",host=r["ip"],source="ONVIF WS-Discovery",notes="Keşif yanıtı doğrulanmamıştır; kanal sayısı, marka ve şifreyi cihazdan doğrulayın.")
            d.update(copy.deepcopy(DEFAULTS));d["brand"]=r["brand"] if r["brand"] in BRANDS else "Genel RTSP";d["device_kind"]="NVR / DVR" if r["kind"]=="Kayıt cihazı" else "Kamera"
            d["onvif_scheme"]=p.scheme;d["onvif_port"]=p.port or (443 if p.scheme=="https" else 80);d["onvif_path"]=p.path or "/onvif/device_service"
            d["web_scheme"]=p.scheme;d["web_port"]=d["onvif_port"];d["sdk_port"]={"Dahua":37777,"Hikvision":8000,"Uniview":80}.get(d["brand"],80)
            # Avoid duplicates even if existing username differs; discovered credentials are unknown.
            if not any(x["method"]=="IP / DNS" and x["host"]==d["host"] for x in self.devices):incoming.append(d)
        self.devices.extend(incoming)
        try:self.persist();self.log_event("Keşif","Yerel ağ",f"{len(incoming)} video aygıtı eklendi.");self.catalog_changed();self.info(f"{len(incoming)} yeni video aygıtı eklendi. Cihaz yöneticisinde kimlik bilgilerini girin.")
        except (OSError,ValueError) as e:self.vault.data["devices"]=old;mb.showerror("Keşif",str(e),parent=self.root)
    def nvr_page(self):
        f=tk.Frame(self.content,bg=PANEL,padx=12,pady=10);f.pack(fill="x",pady=(0,10))
        self.nvr_header=lab(f,"NVR motoru",font=(UI_FONT,14,"bold"));self.nvr_header.pack(anchor="w")
        self.nvr_disk=lab(f,"",fg=MUTED,wraplength=900,justify="left");self.nvr_disk.pack(anchor="w",pady=(4,6))
        row=tk.Frame(f,bg=PANEL);row.pack(fill="x")
        button(row,"Motoru başlat",self.start_nvr,True).pack(side="left");button(row,"Motoru durdur",self.stop_nvr).pack(side="left");button(row,"Disk ayarları",self.nvr_config).pack(side="left");button(row,"Arşiv kitaplığı",self.nvr_archive).pack(side="right")
        toolbar=tk.Frame(self.content,bg=PANEL);toolbar.pack(fill="x",pady=(0,8))
        button(toolbar,"＋ Kayıt planı",self.job_dialog,True).pack(side="left");button(toolbar,"Düzenle",self.edit_job).pack(side="left");button(toolbar,"Aç / Kapat",self.toggle_job).pack(side="left");button(toolbar,"Planı sil",self.delete_job).pack(side="left")
        f=tk.Frame(self.content,bg=PANEL);f.pack(fill="both",expand=True)
        self.job_table=table(f,[("name","Kamera / kanal",180),("quality","Akış",80),("mode","Plan",90),("time","Saat",135),("days","Günler",130),("state","Durum",175)])
        self.job_table.bind("<Double-1>",lambda e:self.edit_job())
        lab(self.content,"Motor açık ve bilgisayar uyanıkken planlı kayıt çalışır. Kilitleme/çıkış kayıt motorunu durdurur; P2P desteklenmez.",bg=BG,fg=MUTED,wraplength=900,justify="left").pack(anchor="w",pady=(6,0));self.refresh_nvr()
    def refresh_nvr(self):
        if not self.has_tab("nvr"):return
        n=self.nvr;cfg=self.vault.data["nvr"];self.nvr_header.configure(text=("● NVR motoru çalışıyor" if n.running else "○ NVR motoru durdu")+f" • {len(n.active)} aktif oturum",fg=GOOD if n.running else TEXT)
        path=Path(cfg["folder"] or self.nvr_default)/"ZeganNVR"
        disk=""
        if n.index:
            try:disk=f" • İndekslenmiş: {n.index.total()/(1024**3):.2f} GB • Boş: {shutil.disk_usage(n.index.root).free/(1024**3):.2f} GB"
            except OSError:pass
        self.nvr_disk.configure(text=f"{path} • Kota {cfg['max_gb']} GB • Boş alan rezervi {cfg['reserve_gb']} GB • {cfg['segment_minutes']} dk bölüm"+disk+(" • Otomatik silme açık" if cfg["cleanup"] else " • Otomatik silme kapalı"))
        selected=self.job_table.selection();self.job_table.delete(*self.job_table.get_children())
        for j in self.vault.data["nvr_jobs"]:
            days=",".join(("Pzt","Sal","Çar","Per","Cum","Cmt","Paz")[x] for x in j["days"])
            state="Kapalı" if not j["enabled"] else n.status.get(j["id"],"Motor durdu" if not n.running else "Bekliyor")
            self.job_table.insert("","end",iid=j["id"],values=(j["name"],"Ana" if j["stream"]==0 else "Alt",j["mode"],f"{j['start']} – {j['end']}" if j["mode"]=="Planlı" else "Tüm gün",days,state))
        for i in selected:
            if self.job_table.exists(i):self.job_table.selection_add(i)
    def start_nvr(self):
        if self.nvr.running:return
        if not self.engine.instance:mb.showwarning("NVR",self.engine.error,parent=self.root);return
        if not self.vault.data["nvr_jobs"]:mb.showinfo("NVR","Önce kayıt planı oluşturun.",parent=self.root);return
        cfg=self.vault.data["nvr"]
        if not mb.askyesno("NVR motoru","Etkin planlar için video kaydı başlatılacak. Kayıt klasörünü ve disk ayarını kontrol ettiniz mi?",parent=self.root):return
        try:self.nvr.start(cfg,self.nvr_default);self.log_event("NVR","Motor","NVR motoru başlatıldı.");self.refresh_nvr()
        except Exception:mb.showerror("NVR","NVR arşiv klasörü açılamadı.",parent=self.root)
    def stop_nvr(self):
        try:self.nvr.stop();self.log_event("NVR","Motor","NVR motoru durduruldu.");self.refresh_nvr()
        except Exception:mb.showwarning("NVR","Kayıt motoru durdurulurken dosya hatası oluştu.",parent=self.root)
    def nvr_config(self):
        if self.nvr.running:mb.showinfo("Disk ayarları","Önce NVR motorunu durdurun.",parent=self.root);return
        c=self.vault.data["nvr"];w=tk.Toplevel(self.root);w.title("NVR disk ayarları");w.transient(self.root);w.grab_set();w.configure(bg=PANEL)
        f=tk.Frame(w,bg=PANEL,padx=17,pady=14);f.pack(fill="both",expand=True)
        folder=tk.StringVar(value=c["folder"] or str(self.nvr_default));row=tk.Frame(f,bg=PANEL);row.pack(fill="x");ttk.Entry(row,textvariable=folder,width=42).pack(side="left",fill="x",expand=True)
        def choose():
            p=fd.askdirectory(parent=w)
            if p:folder.set(p)
        button(row,"Klasör seç",choose).pack(side="right")
        vars={}
        for key,title in (("reserve_gb","Boş alan rezervi GB"),("max_gb","Arşiv kotası GB"),("retention_days","Saklama süresi gün"),("segment_minutes","Bölüm süresi dakika")):
            row=tk.Frame(f,bg=PANEL);row.pack(fill="x",pady=5);lab(row,title).pack(side="left");v=vars[key]=tk.StringVar(value=str(c[key]));ttk.Entry(row,textvariable=v,width=12).pack(side="right")
        cleanup=tk.BooleanVar(value=c["cleanup"]);ttk.Checkbutton(f,text="Kotada / saklama süresinde en eski yönetilen NVR bölümlerini sil",variable=cleanup).pack(anchor="w",pady=8)
        lab(f,"Kapalıysa kota veya rezerv sınırında motor kayıt yapmaz. Açıkken yalnızca Zegan NVR indeksindeki dosyalar silinir; başka dosyalar korunur.",fg=MUTED,wraplength=480,justify="left").pack(anchor="w")
        def save():
            old=copy.deepcopy(c);new=dict(c)
            try:
                new.update({k:int(v.get()) for k,v in vars.items()});new["folder"]=folder.get().strip();new["cleanup"]=cleanup.get()
                if new["cleanup"] and not c["cleanup"] and not mb.askyesno("Otomatik silme","Eski yönetilen video bölümleri saklama süresi/kota/boş alan koşuluna göre kalıcı silinecektir. Açmak istiyor musunuz?",parent=w):return
                self.vault.data["nvr"]=new;normalize_config(self.vault.data);self.persist();w.destroy();self.refresh_nvr()
            except (ValueError,OSError) as ex:self.vault.data["nvr"]=old;mb.showwarning("Ayarlar",str(ex),parent=w)
        button(f,"Kaydet",save,True).pack(anchor="e",pady=(10,0))
    def edit_job(self):
        ids=self.job_table.selection()
        if len(ids)==1:self.job_dialog(next(j for j in self.vault.data["nvr_jobs"] if j["id"]==ids[0]))
    def job_dialog(self,old=None):
        if self.nvr.running:mb.showinfo("NVR planı","Plan düzenlemeden önce NVR motorunu durdurun.",parent=self.root);return
        ds=[d for d in self.devices if d["method"]=="IP / DNS"]
        if not ds:mb.showinfo("NVR","IP / DNS video cihazı ekleyin.",parent=self.root);return
        w=tk.Toplevel(self.root);w.title("Kayıt planı");w.transient(self.root);w.grab_set();w.configure(bg=PANEL)
        f=tk.Frame(w,bg=PANEL,padx=16,pady=14);f.pack(fill="both",expand=True)
        lab(f,"Cihaz").pack(anchor="w");cb=ttk.Combobox(f,values=[f"{d['name']} ({d['channels']} kanal)" for d in ds],state="readonly",width=42);cb.pack(fill="x",pady=5)
        cb.current(next((i for i,d in enumerate(ds) if old and d["id"]==old["device"]),0))
        lab(f,"Kanal(lar) — ör. 1,3-6").pack(anchor="w");channels=tk.StringVar(value=str(old["channel"]) if old else "1");ttk.Entry(f,textvariable=channels).pack(fill="x",pady=5)
        stream=tk.StringVar(value="Alt" if old and old["stream"] else "Ana");lab(f,"Kayıt akışı").pack(anchor="w");ttk.Combobox(f,textvariable=stream,values=("Ana","Alt"),state="readonly").pack(fill="x",pady=5)
        schedule=groups_schedule(f,old)
        def save():
            prev=copy.deepcopy(self.vault.data["nvr_jobs"])
            try:
                d=ds[cb.current()];cs=channel_list(channels.get(),d["channels"]);s=schedule()
                if not cs:raise ValueError("Kanal seçin.")
                if old and len(cs)!=1:raise ValueError("Düzenlemede bir kanal seçin; toplu ekleme yeni plan ekranında.")
                others=[j for j in self.vault.data["nvr_jobs"] if not old or j["id"]!=old["id"]]
                new=[]
                for c in cs:
                    if any(j["device"]==d["id"] and j["channel"]==c for j in others):raise ValueError(f"Kanal {c} için plan zaten var.")
                    j=new_job(d,c,0 if stream.get()=="Ana" else 1,s["mode"],s["days"],s["start"],s["end"])
                    if old:j["id"]=old["id"];j["enabled"]=old["enabled"]
                    validate_job(j,{x["id"]:x for x in self.devices});new.append(j)
                self.vault.data["nvr_jobs"]=others+new;self.persist();w.destroy();self.refresh_nvr()
            except (ValueError,OSError) as e:self.vault.data["nvr_jobs"]=prev;mb.showwarning("NVR planı",str(e),parent=w)
        button(f,"Kaydet",save,True).pack(anchor="e")
    def toggle_job(self):
        ids=set(self.job_table.selection())
        for j in self.vault.data["nvr_jobs"]:
            if j["id"] in ids:j["enabled"]=not j["enabled"]
        self.persist();self.refresh_nvr()
    def delete_job(self):
        if self.nvr.running:mb.showinfo("NVR","Önce NVR motorunu durdurun.",parent=self.root);return
        ids=set(self.job_table.selection())
        if ids and mb.askyesno("Planı sil","Seçili planlar silinsin mi? Kayıt dosyaları silinmez.",parent=self.root):
            self.vault.data["nvr_jobs"]=[j for j in self.vault.data["nvr_jobs"] if j["id"] not in ids];self.persist();self.refresh_nvr()
    def nvr_archive(self):
        w=tk.Toplevel(self.root);w.title("NVR kayıt arşivi");w.transient(self.root);w.configure(bg=PANEL);w.geometry("900x550");w.grab_set()
        f=tk.Frame(w,bg=PANEL,padx=12,pady=10);f.pack(fill="both",expand=True)
        row=tk.Frame(f,bg=PANEL);row.pack(fill="x");search=tk.StringVar();start=tk.StringVar();end=tk.StringVar()
        for title,v,width in (("Cihaz / kanal",search,20),("Başlangıç YYYY-AA-GG",start,13),("Bitiş YYYY-AA-GG",end,13)):
            lab(row,title).pack(side="left");ttk.Entry(row,textvariable=v,width=width).pack(side="left",padx=4)
        grid=table(f,[("name","Cihaz",150),("channel","Kanal",55),("begin","Başlangıç",150),("end","Bitiş",150),("size","MB",80),("state","Durum",100)])
        paths={}
        def update():
            idx=None;owned=False
            try:
                if self.nvr.index:idx=self.nvr.index
                else:
                    root=Path(self.vault.data["nvr"]["folder"] or self.nvr_default)/"ZeganNVR"
                    if not (root/"zegan_nvr_index.sqlite3").exists():self.info("NVR arşivi boş.");return
                    idx=Index(root);owned=True
                a=datetime.strptime(start.get(),"%Y-%m-%d").timestamp() if start.get() else None
                from datetime import timedelta
                b=(datetime.strptime(end.get(),"%Y-%m-%d")+timedelta(days=1)).timestamp() if end.get() else None
                grid.delete(*grid.get_children());paths.clear()
                for i,r in enumerate(idx.query(a,b,search.get())):
                    p=idx.safe_path(r["name"])
                    if p and p.is_file() and r["size"]>0:
                        paths[str(i)]=p;fmt=lambda ts:datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else "—"
                        grid.insert("","end",iid=str(i),values=(r["device"],r["channel"],fmt(r["start"]),fmt(r["end"]),f"{r['size']/1024**2:.1f}",r["state"]))
            except (OSError,ValueError) as e:mb.showwarning("Arşiv",str(e),parent=w)
            finally:
                if owned and idx:idx.close()
        def play():
            sel=grid.selection()
            if not sel:return
            p=paths.get(sel[0])
            if not p:return
            w.destroy();self.switch("files");self.stop_local()
            try:self.local_player=self.engine.new(self.local_frame,str(p),local=True);self.file_title.configure(text=p.name)
            except Exception:mb.showwarning("Arşiv",self.engine.error or "Kayıt dosyası oynatılamadı.",parent=self.root)
        button(row,"Ara",update,True).pack(side="right");button(f,"Seçili bölümü oynat",play,True).pack(anchor="e",pady=7);grid.bind("<Double-1>",lambda e:play());update()
    def tours_page(self):
        f=tk.Frame(self.content,bg=PANEL,padx=12,pady=10);f.pack(fill="x",pady=(0,10))
        self.tour_header=lab(f,"PTZ tur motoru",font=(UI_FONT,14,"bold"));self.tour_header.pack(anchor="w")
        lab(f,"ONVIF PTZ profiline bağlı cihazda tanımlı ön ayarlar sıra ve bekleme süresi ile çalıştırılır.",fg=MUTED,wraplength=850,justify="left").pack(anchor="w",pady=5)
        row=tk.Frame(f,bg=PANEL);row.pack(fill="x");button(row,"Tur motorunu başlat",self.start_tours,True).pack(side="left");button(row,"Tur motorunu durdur",self.stop_tours).pack(side="left");button(row,"＋ Tur oluştur",self.tour_dialog).pack(side="right")
        toolbar=tk.Frame(self.content,bg=PANEL);toolbar.pack(fill="x",pady=(0,6));button(toolbar,"Aç / Kapat",self.toggle_tour_job).pack(side="left");button(toolbar,"Turu sil",self.delete_tour).pack(side="left")
        g=tk.Frame(self.content,bg=PANEL);g.pack(fill="both",expand=True)
        self.tours_table=table(g,[("name","Tur adı",160),("device","Cihaz",150),("steps","Ön ayar / bekleme",230),("plan","Plan",145),("state","Durum",180)])
        self.refresh_tours()
    def refresh_tours(self):
        if not self.has_tab("tours"):return
        self.tour_header.configure(text="● PTZ tur motoru çalışıyor" if self.tours.running else "○ PTZ tur motoru durdu",fg=GOOD if self.tours.running else TEXT)
        selected=self.tours_table.selection();self.tours_table.delete(*self.tours_table.get_children())
        for t in self.vault.data["ptz_tours"]:
            d=self.get_device(t["device"]);s=self.tours.states.get(t["id"],{})
            status="Kapalı" if not t["enabled"] else s.get("status","Bekliyor" if self.tours.running else "Motor durdu")
            steps=" → ".join(f"{x['name']} ({x['dwell']} sn)" for x in t["steps"])
            self.tours_table.insert("","end",iid=t["id"],values=(t["name"],d["name"] if d else "Cihaz yok",steps,t["mode"] if t["mode"]=="24/7" else t["start"]+" – "+t["end"],status))
        for id in selected:
            if self.tours_table.exists(id):self.tours_table.selection_add(id)
    def start_tours(self):
        if not self.vault.data["ptz_tours"]:mb.showinfo("PTZ turları","Önce tur oluşturun.",parent=self.root);return
        if mb.askyesno("PTZ tur motoru","Etkin zaman planlarındaki kameralar, cihazda tanımlı ön ayar konumlarına otomatik hareket edecek. Başlatılsın mı?",parent=self.root):
            self.tours.start();self.log_event("PTZ turu","Motor","Tur motoru başlatıldı.");self.refresh_tours()
    def stop_tours(self):
        self.tours.stop();self.log_event("PTZ turu","Motor","Yeni ön ayar çağrıları durduruldu.");self.refresh_tours();self.info("Yeni PTZ komutları durdu. Gönderilmiş ön ayar komutu tamamlanabilir.")
    def toggle_tour_job(self):
        ids=set(self.tours_table.selection())
        for t in self.vault.data["ptz_tours"]:
            if t["id"] in ids:t["enabled"]=not t["enabled"]
        self.persist();self.refresh_tours()
    def delete_tour(self):
        if self.tours.running:mb.showinfo("PTZ","Önce tur motorunu durdurun.",parent=self.root);return
        ids=set(self.tours_table.selection())
        if ids and mb.askyesno("Tur sil","Seçili tur planı silinsin mi? Kameradaki ön ayarlar değişmez.",parent=self.root):
            self.vault.data["ptz_tours"]=[t for t in self.vault.data["ptz_tours"] if t["id"] not in ids];self.persist();self.refresh_tours()
    def tour_dialog(self):
        if self.tours.running:mb.showinfo("PTZ","Önce tur motorunu durdurun.",parent=self.root);return
        ds=[d for d in self.devices if d["method"]=="IP / DNS" and d["username"] and d["password"]]
        if not ds:mb.showinfo("PTZ","Önce IP/DNS cihazı ve yetkili ONVIF kimlik bilgilerini kaydedin.",parent=self.root);return
        w=tk.Toplevel(self.root);w.title("ONVIF PTZ tur planı");w.transient(self.root);w.grab_set();w.configure(bg=PANEL);w.geometry("700x640")
        f=tk.Frame(w,bg=PANEL,padx=14,pady=10);f.pack(fill="both",expand=True)
        name=tk.StringVar(value="PTZ turu");row=tk.Frame(f,bg=PANEL);row.pack(fill="x",pady=3);lab(row,"Tur adı").pack(side="left");ttk.Entry(row,textvariable=name).pack(side="left",fill="x",expand=True,padx=6)
        row=tk.Frame(f,bg=PANEL);row.pack(fill="x",pady=3);lab(row,"Cihaz").pack(side="left");dev=ttk.Combobox(row,values=[d["name"] for d in ds],state="readonly",width=29);dev.pack(side="left",padx=6);dev.current(0)
        profile=ttk.Combobox(f,state="readonly");preset=ttk.Combobox(f,state="readonly");profiles=[];presets=[];steps=[];results=queue.Queue();busy=[False];device_key=[None];profile_key=[None]
        status=lab(f,"Cihazın ONVIF servisi etkin olmalı.",fg=MUTED,wraplength=640,justify="left")
        def clear_steps():
            steps.clear();grid.delete(*grid.get_children())
        def device_changed(e=None):
            profiles.clear();presets.clear();profile.configure(values=[]);profile.set("");preset.configure(values=[]);preset.set("");device_key[0]=None;profile_key[0]=None;clear_steps()
        dev.bind("<<ComboboxSelected>>",device_changed)
        def work(kind):
            if busy[0]:return
            d=copy.deepcopy(ds[dev.current()])
            if d.get("onvif_scheme")=="http" and not mb.askyesno("ONVIF HTTP","Cihaz HTTP kullanıyor. Yalnızca güvenilir özel ağ/VPN üzerinde devam edin. Bu cihaza yetkili ONVIF isteği gönderilsin mi?",parent=w):return
            if kind=="presets" and (profile.current()<0 or device_key[0]!=d["id"]):return
            token=profiles[profile.current()]["token"] if kind=="presets" else None
            busy[0]=True;status.configure(text="Cihaz sorgulanıyor…")
            def run():
                try:
                    client=Client(d)
                    value=[p for p in client.profiles() if p["ptz"]] if kind=="profiles" else client.presets(token)
                    results.put((kind,d["id"],token,value,None))
                except Exception:results.put((kind,d["id"],token,[],"ONVIF sorgusu doğrulanamadı. Servis, yetki, saat ve sertifikayı kontrol edin."))
            Thread(target=run,daemon=True).start()
        button(row,"Profilleri al",lambda:work("profiles"),True).pack(side="right")
        row=tk.Frame(f,bg=PANEL);row.pack(fill="x",pady=3);lab(row,"PTZ profili").pack(side="left");profile=ttk.Combobox(row,state="readonly",width=34);profile.pack(side="left",padx=5);button(row,"Ön ayarları al",lambda:work("presets"),True).pack(side="right")
        def profile_changed(e=None):
            presets.clear();preset.set("");preset.configure(values=[]);profile_key[0]=None;clear_steps()
        profile.bind("<<ComboboxSelected>>",profile_changed)
        row=tk.Frame(f,bg=PANEL);row.pack(fill="x",pady=3);lab(row,"Ön ayar").pack(side="left");preset=ttk.Combobox(row,state="readonly",width=24);preset.pack(side="left",padx=4);lab(row,"Bekleme sn").pack(side="left");dwell=tk.StringVar(value="20");ttk.Entry(row,textvariable=dwell,width=7).pack(side="left")
        def render():
            grid.delete(*grid.get_children())
            for i,s in enumerate(steps):grid.insert("","end",iid=str(i),values=(i+1,s["name"],s["dwell"]))
        def add():
            n=preset.current()
            if n<0 or not profile_key[0]:return
            try:v=int(dwell.get())
            except ValueError:v=0
            if not 5<=v<=3600:mb.showwarning("PTZ","Bekleme 5–3600 saniye olmalı.",parent=w);return
            p=presets[n];steps.append({"preset":p["token"],"name":p["name"],"dwell":v});render()
        button(row,"Adım ekle",add).pack(side="right");status.pack(anchor="w",pady=3)
        group=tk.Frame(f,bg=PANEL);group.pack(fill="both",expand=True);grid=table(group,[("order","Sıra",60),("name","Ön ayar",300),("wait","Bekleme (sn)",115)],height=5)
        def remove():
            for n in sorted((int(x) for x in grid.selection()),reverse=True):steps.pop(n)
            render()
        def move(diff):
            sel=grid.selection()
            if len(sel)!=1:return
            i=int(sel[0]);j=i+diff
            if 0<=j<len(steps):steps[i],steps[j]=steps[j],steps[i];render();grid.selection_set(str(j))
        row=tk.Frame(f,bg=PANEL);row.pack(fill="x");button(row,"Yukarı",lambda:move(-1)).pack(side="left");button(row,"Aşağı",lambda:move(1)).pack(side="left");button(row,"Adımı sil",remove).pack(side="right")
        sched=groups_schedule(f)
        def poll():
            if not w.winfo_exists():return
            try:
                while True:
                    kind,did,token,value,error=results.get_nowait();busy[0]=False
                    if ds[dev.current()]["id"]!=did:continue
                    if error:status.configure(text=error);continue
                    if kind=="profiles":
                        profiles[:]=value;device_key[0]=did;profile.configure(values=[p["name"]+" • "+p["token"] for p in value]);profile.set("");profile_changed()
                        if value:profile.current(0)
                        status.configure(text=f"{len(value)} PTZ profili bulundu.")
                    elif profile.current()>=0 and profiles[profile.current()]["token"]==token:
                        presets[:]=value;profile_key[0]=token;preset.configure(values=[p["name"]+" • "+p["token"] for p in value]);preset.set("");clear_steps()
                        if value:preset.current(0)
                        status.configure(text=f"{len(value)} cihaz ön ayarı bulundu.")
            except queue.Empty:pass
            w.after(200,poll)
        def save():
            try:
                d=ds[dev.current()]
                if device_key[0]!=d["id"] or not profile_key[0]:raise ValueError("Cihazın PTZ profili ve ön ayarları alınmalı.")
                t=dict(id=uuid.uuid4().hex,device=d["id"],name=name.get().strip(),profile=profile_key[0],steps=copy.deepcopy(steps),enabled=True,**sched())
                validate_tour(t,{x["id"]:x for x in self.devices})
                if any(x["device"]==t["device"] and x["profile"]==t["profile"] for x in self.vault.data["ptz_tours"]):raise ValueError("Bu PTZ profili için zaten tur var; eski turu silin.")
                self.vault.data["ptz_tours"].append(t)
                try:self.persist()
                except Exception:self.vault.data["ptz_tours"].pop();raise
                w.destroy();self.refresh_tours()
            except (ValueError,OSError) as e:mb.showwarning("PTZ turu",str(e),parent=w)
        button(f,"Tur planını kaydet",save,True).pack(anchor="e",pady=5);poll()
