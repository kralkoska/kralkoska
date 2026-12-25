from __future__ import annotations
import os, sys, copy, socket, queue, threading, time, shutil, webbrowser, csv
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from datetime import datetime
from platform_support import UI_FONT, IS_MAC, VERSION, TAB_CLOSE, data_dir, foreign_record_folder, diagnostics, open_directory
import tkinter as tk
from tkinter import ttk, messagebox as mb, filedialog as fd, simpledialog as sd
from model import Vault, VaultError, blank_device, validate_device, read_smartpss, merge_devices, stream_url, export_csv, decrypt, clean_host
from player import Engine
from nvr_ui import NvrUI
from workspace_ui import WorkspaceUI,TITLES
from advanced import BRANDS, DEVICE_KINDS
from advanced import upgrade_data, validate_extension, rtsp_url, archive_url, channel_title, web_url, probe_port, add_event, safe_record_path, list_recordings, ARCHIVE_MODES, recall_preset

BG="#edf2f7"; PANEL="#ffffff"; NAV="#142d46"; NAV2="#203e58"; TEXT="#17334b"; MUTED="#60778b"; ACC="#0078ad"; CYAN="#24bce2"; BORDER="#d4e0e9"; DARK="#101c29"; TILE="#1c3042"; GOOD="#15835d"; WARN="#b7791f"
BASE=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))
DATA=data_dir()
VAULT=DATA/"cihazlar.zgv"

def icon_window(w):
    try:
        if IS_MAC:return
        w.iconbitmap(str(BASE/"assets"/"zegan.ico"))
    except Exception: pass
def lbl(parent,text="",font=(UI_FONT,10),bg=PANEL,fg=TEXT,**kw):
    return tk.Label(parent,text=text,font=font,bg=bg,fg=fg,**kw)
def btn(parent,text,cmd,accent=False,**kw):
    return tk.Button(parent,text=text,command=cmd,bg=ACC if accent else PANEL,fg=TEXT if IS_MAC else ("white" if accent else TEXT),
        activebackground="#00648f" if accent else "#dfeef7",activeforeground=TEXT if IS_MAC else ("white" if accent else TEXT),
        relief="flat",bd=0,padx=12,pady=8,font=(UI_FONT,10,"bold"),cursor="hand2",**kw)
def field(parent,var,show=None):
    return ttk.Entry(parent,textvariable=var,show=show or "")
def clear(parent):
    for w in parent.winfo_children(): w.destroy()

class Login:
    def __init__(self,root,path):
        self.root=root; self.path=path; self.vault=None
        root.title("Zegan Vision • Güvenli giriş"); root.minsize(1,1); root.state("normal"); root.geometry("530x515"); root.resizable(False,False); root.configure(bg=BG); icon_window(root)
        p=tk.Frame(root,bg=PANEL,padx=32,pady=22); p.pack(fill="both",expand=True,padx=18,pady=18)
        try:
            self.logo=tk.PhotoImage(file=str(BASE/"assets"/"zegan_logo.png")); self.login_img=self.logo.subsample(2,2); lbl(p,image=self.login_img).pack(pady=(2,8))
        except Exception: lbl(p,"ZEGAN BİLİŞİM",font=(UI_FONT,20,"bold")).pack()
        lbl(p,"Vision  •  Güvenli giriş",font=(UI_FONT,18,"bold")).pack(anchor="w",pady=(4,8))
        self.msg=lbl(p,"Ana parolanız ile şifreli cihaz kasasını açın." if path.exists() else "İlk kullanım: en az 10 karakterli bir ana parola oluşturun.",wraplength=405,justify="left",fg=MUTED); self.msg.pack(anchor="w",pady=(0,12))
        self.password=tk.StringVar(); self.confirm=tk.StringVar()
        lbl(p,"Ana parola").pack(anchor="w"); a=field(p,self.password,"●"); a.pack(fill="x",pady=(3,8)); a.focus_set()
        if not path.exists():
            lbl(p,"Ana parola tekrar").pack(anchor="w"); field(p,self.confirm,"●").pack(fill="x",pady=(3,8))
        btn(p,"Kasayı aç" if path.exists() else "Kasa oluştur",self.submit,True).pack(fill="x",pady=(8,0))
        if not path.exists():
            btn(p,"Mevcut şifreli yedeği kullan",self.import_backup).pack(fill="x",pady=(5,0))
        root.bind("<Return>",lambda e:self.submit())
    def import_backup(self):
        file=fd.askopenfilename(parent=self.root,filetypes=[("Zegan kasa","*.zgv"),("Tüm dosyalar","*")])
        if not file:return
        secret=sd.askstring("Şifreli yedek","Yedeğin ana parolası:",show="●",parent=self.root)
        if secret is None:return
        try:
            data=upgrade_data(decrypt(Path(file).read_bytes(),secret))
            if foreign_record_folder(data["nvr"]["folder"]):
                if not mb.askyesno("NVR klasörü","NVR kayıt klasörü diğer işletim sistemine ait. Yerel varsayılan klasör kullanılsın mı?",parent=self.root):return
                data["nvr"]["folder"]=""
            if self.path.exists():raise VaultError("Kasa zaten mevcut. Mevcut kasayı açıp Ayarlar üzerinden geri yükleyin.")
            self.vault=Vault(self.path,secret,data)
            self.vault.save()
            self.root.unbind("<Return>");clear(self.root);App(self.root,self.vault)
        except (ValueError,OSError) as exc:mb.showerror("Şifreli yedek",str(exc),parent=self.root)
    def submit(self):
        val=self.password.get()
        try:
            if self.path.exists(): self.vault=Vault.open(self.path,val)
            else:
                if val!=self.confirm.get(): raise VaultError("Parolalar eşleşmiyor.")
                self.vault=Vault.create(self.path,val)
            self.password.set(""); self.confirm.set(""); self.root.unbind("<Return>"); clear(self.root)
            App(self.root,self.vault)
        except (VaultError,OSError) as exc: mb.showerror("Giriş",str(exc),parent=self.root)

class DeviceDialog:
    def __init__(self,app,device=None):
        self.app=app; self.orig=device; self.data=copy.deepcopy(device or blank_device()); self.vars={}
        w=self.w=tk.Toplevel(app.root); w.title("Cihazı düzenle" if device else "Cihaz ekle"); w.configure(bg=PANEL); w.transient(app.root); w.grab_set(); w.resizable(False,False); icon_window(w)
        form=tk.Frame(w,bg=PANEL,padx=24,pady=20); form.pack(fill="both",expand=True)
        lbl(form,"Cihaz bilgileri",font=(UI_FONT,17,"bold")).grid(row=0,column=0,columnspan=3,sticky="w",pady=(0,12))
        labels=[("name","Cihaz adı"),("group","Grup"),("method","Bağlantı"),("host","IP / DNS"),("serial","Seri numarası"),("sdk_port","Cihaz SDK portu"),("rtsp_port","RTSP portu"),("username","Kullanıcı adı"),("password","Parola"),("channels","Kanal sayısı"),("notes","Not")]
        for i,(k,t) in enumerate(labels,1):
            lbl(form,t).grid(row=i,column=0,sticky="w",padx=(0,16),pady=5)
            v=self.vars[k]=tk.StringVar(value=str(self.data[k]))
            if k=="method": input=ttk.Combobox(form,textvariable=v,values=("IP / DNS","SN / P2P"),state="readonly",width=31)
            else: input=field(form,v,"●" if k=="password" else None)
            input.grid(row=i,column=1,sticky="ew",pady=5,ipadx=7,ipady=3)
            if k=="password":
                self.password_entry=input; self.eye=btn(form,"👁 Göster",self.toggle); self.eye.grid(row=i,column=2,padx=(7,0))
        self.hide_id=None
        form.columnconfigure(1,minsize=270)
        note="SN / P2P kayıtları yalnızca envanter içindir. RTSP izleme için IP / DNS, gerçek RTSP portu ve bilinen parola gerekir."
        lbl(form,note,fg=MUTED,wraplength=470,justify="left").grid(row=12,column=0,columnspan=3,sticky="w",pady=(12,10))
        f=tk.Frame(form,bg=PANEL); f.grid(row=13,column=0,columnspan=3,sticky="e")
        btn(f,"Vazgeç",w.destroy).pack(side="left",padx=5); btn(f,"Kaydet",self.save,True).pack(side="left")
        w.protocol("WM_DELETE_WINDOW",w.destroy); w.bind("<Escape>",lambda e:w.destroy())
    def hide(self):
        self.hide_id=None
        if self.w.winfo_exists():
            self.password_entry.configure(show="●"); self.eye.configure(text="👁 Göster")
    def toggle(self):
        if self.hide_id: self.w.after_cancel(self.hide_id); self.hide_id=None
        if self.password_entry.cget("show"):
            check=sd.askstring("Parolayı göster","Ana parolanızı doğrulayın:",show="●",parent=self.w)
            if check!=self.app.vault.password:
                if check is not None: mb.showwarning("Parola","Ana parola yanlış.",parent=self.w)
                return
            self.password_entry.configure(show=""); self.eye.configure(text="Gizle"); self.hide_id=self.w.after(20000,self.hide)
        else: self.hide()
    def save(self):
        try:
            d=self.data
            for k,v in self.vars.items(): d[k]=int(v.get()) if k in ("sdk_port","rtsp_port","channels") else (v.get() if k=="password" else v.get().strip())
            d["group"]=d["group"] or "Genel"
            if d["method"]=="IP / DNS": d["host"]=clean_host(d["host"])
            validate_device(d)
            self.app.save_device(d,self.orig)
            self.vars["password"].set(""); self.w.destroy()
        except (ValueError,OSError) as e: mb.showerror("Cihaz bilgisi",str(e),parent=self.w)

class App(WorkspaceUI,NvrUI):
    def __init__(self,root,vault):
        self.root=root; self.vault=vault; upgrade_data(self.vault.data); self.engine=Engine(); self.monitor_id=None; self.monitor_due=False; self.probe_running=False; self.probe_results=queue.Queue(); self.ptz_results=queue.Queue(); self.ptz_busy=False; self.port_info={}; self.events_dirty=False; self.last_event_save=0; self.tour_id=None; self.tour_interval=0; self.recordings={}; self.record_folder=DATA/"Recordings"; self.zoom_slot=None; self.muted=True; self.last_states={}; self.last_record_check=0; self.players={}; self.frames={}; self.selected_slot=0; self.view_index=0; self.status={}; self.jobs=queue.Queue(); self.local_player=None; self.local_name=""; self.page=""
        root.title(f"Zegan Vision {VERSION} • Video Yönetim Sistemi"); root.configure(bg=BG); root.resizable(True,True); root.geometry(f"{min(1360,root.winfo_screenwidth()-35)}x{min(830,root.winfo_screenheight()-85)}"); root.minsize(min(1050,root.winfo_screenwidth()-35),min(680,root.winfo_screenheight()-85)); icon_window(root)
        try:
            if not IS_MAC:root.state("zoomed")
        except Exception: pass
        self.style=ttk.Style(root); self.style.theme_use("clam")
        self.style.configure(".",font=(UI_FONT,10),background=PANEL,foreground=TEXT,fieldbackground=PANEL)
        self.style.configure("Treeview",background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=31,borderwidth=0)
        self.style.configure("Treeview.Heading",background="#e1ecf4",foreground=NAV,font=(UI_FONT,10,"bold"),padding=8)
        self.style.map("Treeview",background=[("selected","#ceeaf8")],foreground=[("selected",NAV)])
        self.style.configure("TEntry",padding=6); self.style.configure("TCombobox",padding=5)
        self.init_nvr(DATA); self.init_workspace()
        self.root.protocol("WM_DELETE_WINDOW",self.close); self.root.bind("<F11>",lambda e:self.root.attributes("-fullscreen",not bool(self.root.attributes("-fullscreen")))); self.root.bind("<Escape>",lambda e:self.root.attributes("-fullscreen",False))
        self.poll_id=root.after(600,self.poll)
    @property
    def devices(self): return self.vault.data["devices"]
    @property
    def views(self): return self.vault.data["views"]
    def get_device(self,id): return next((d for d in self.devices if d["id"]==id),None)
    def info(self,s): self.bar.configure(text=s)
    def persist(self):
        upgrade_data(self.vault.data); self.vault.save(); self.events_dirty=False; self.last_event_save=time.monotonic()
    def switch(self,key):
        requested_mode={"archive":"archive","files":"files"}.get(key)
        if requested_mode:key="playback"
        previous=self.page
        self.tabs.open(key);created=not self.has_tab(key)
        if previous=="live" and key!="live":self.cancel_tour()
        if created:
            frame=tk.Frame(self.stage,bg=BG);frame.grid(row=0,column=0,sticky="nsew");self.tab_frames[key]=frame
            self.content=frame;self.page=key
            self.build_module(key)
        self.page=key;self.content=self.tab_frames[key];self.content.tkraise();self.engine.set_active_container(self.content)
        if requested_mode:self.show_playback_mode(requested_mode)
        if key=="devices":self.refresh_table()
        if key=="inventory":self.refresh_inventory()
        if key=="discover":self.refresh_discovery()
        if key=="nvr":self.refresh_nvr()
        if key=="tours":self.refresh_tours()
        if key=="events":self.update_events()
        if key=="ports":self.refresh_ports()
        self.tab_strip()
    def build_module(self,key):
        if key!="home":
            lbl(self.content,TITLES[key],font=(UI_FONT,18,"bold"),bg=BG).pack(anchor="w",pady=(0,9))
        {"home":self.home_page,"inventory":self.inventory_page,"devices":self.device_page,"discover":self.discover_page,"live":self.live_page,"playback":self.playback_page,"ports":self.port_page,"nvr":self.nvr_page,"tours":self.tours_page,"events":self.events_page,"settings":self.settings_page}[key]()
    def close_tab(self,key):
        if not self.has_tab(key) or key=="home":return
        if key=="live":
            self.cancel_tour();self.stop_all();self.zoom_slot=None;self.frames={};self.labels={};self.tiles={}
        if key=="playback":
            self.stop_local();self.playback_mode=None
        if key=="ports":self.cancel_port_scan()
        if key=="discover":self.cancel_discovery()
        active=self.page==key
        self.tabs.close(key);self.tab_frames.pop(key).destroy()
        if active:self.switch(self.tabs.active)
        else:self.tab_strip()
    def rebuild_module(self,key):
        if not self.has_tab(key):return
        prior=self.content;self.content=self.tab_frames[key]
        try:
            clear(self.content);self.build_module(key)
        finally:self.content=prior
    def catalog_changed(self,reset_streams=False):
        if reset_streams:
            self.cancel_tour();self.stop_all();self.stop_local()
        if self.has_tab("devices"):self.rebuild_module("devices")
        if self.has_tab("inventory"):self.refresh_inventory()
        if self.has_tab("live"):
            self.refresh_live_tree()
            for i in self.labels:self.update_tile(i)
        if self.has_tab("playback") and self.playback_mode=="archive":
            selected=self.archive_combo.current()
            did=self.archive_devices[selected]["id"] if 0<=selected<len(self.archive_devices) else None
            self.archive_devices=[d for d in self.devices if d["method"]=="IP / DNS"]
            self.archive_combo.configure(values=[f"{d['name']} · {d['host']}" for d in self.archive_devices])
            if self.archive_devices:self.archive_combo.current(next((i for i,d in enumerate(self.archive_devices) if d["id"]==did),0))
            else:self.archive_combo.set("")
    def playback_page(self):
        toolbar=tk.Frame(self.content,bg=PANEL);toolbar.pack(fill="x",pady=(0,8))
        self.playback_buttons={}
        for k,t in (("archive","Uzak cihaz arşivi"),("files","Yerel dosya oynatma")):
            b=btn(toolbar,t,lambda mode=k:self.show_playback_mode(mode));b.pack(side="left",padx=3,pady=4);self.playback_buttons[k]=b
        btn(toolbar,"NVR kayıt arşivi",self.nvr_archive).pack(side="right",padx=6)
        self.playback_panel=tk.Frame(self.content,bg=BG);self.playback_panel.pack(fill="both",expand=True);self.playback_mode=None
        self.show_playback_mode("archive")
    def show_playback_mode(self,mode):
        if self.playback_mode==mode:return
        self.stop_local();clear(self.playback_panel);self.playback_mode=mode
        for k,b in self.playback_buttons.items():b.configure(bg=ACC if k==mode else PANEL,fg=TEXT if IS_MAC else ("white" if k==mode else TEXT))
        prior=self.content;self.content=self.playback_panel
        try:(self.archive_page if mode=="archive" else self.file_page)()
        finally:self.content=prior
    def stat(self,parent,title,value,accent=ACC):
        f=tk.Frame(parent,bg=PANEL,highlightbackground=BORDER,highlightthickness=1,padx=16,pady=10); f.pack(side="left",fill="both",expand=True,padx=(0,9))
        lbl(f,title,fg=MUTED).pack(anchor="w"); lbl(f,str(value),font=(UI_FONT,22,"bold"),fg=accent).pack(anchor="w")
    def device_page(self):
        stats=tk.Frame(self.content,bg=BG); stats.pack(fill="x",pady=(0,14))
        self.stat(stats,"Cihaz",len(self.devices)); self.stat(stats,"Tanımlı kanal",sum(d["channels"] for d in self.devices)); self.stat(stats,"Parola gerekli",sum(not d["password"] for d in self.devices),WARN); self.stat(stats,"SN / P2P",sum(d["method"]=="SN / P2P" for d in self.devices))
        panel=tk.Frame(self.content,bg=PANEL,highlightthickness=1,highlightbackground=BORDER); panel.pack(fill="both",expand=True)
        tools=tk.Frame(panel,bg=PANEL); tools.pack(fill="x",padx=12,pady=10)
        btn(tools,"＋ Cihaz ekle",lambda:DeviceDialog(self),True).pack(side="left",padx=(0,6))
        btn(tools,"XML içe aktar",self.import_xml).pack(side="left")
        btn(tools,"Düzenle / 👁",self.edit_selected).pack(side="left")
        btn(tools,"Sil",self.delete_selected).pack(side="left")
        btn(tools,"RTSP port testi",self.test_selected).pack(side="left")
        btn(tools,"CSV",self.save_csv).pack(side="left")
        extra=tk.Frame(panel,bg=PANEL); extra.pack(fill="x",padx=12,pady=(0,6))
        btn(extra,"Gelişmiş cihaz ayarları",self.advanced_device).pack(side="left"); btn(extra,"Web arayüzü",self.open_device_web).pack(side="left"); btn(extra,"ONVIF doğrula",self.verify_onvif).pack(side="left"); btn(extra,"Tüm IP cihazlarını test et",lambda:self.start_probe(self.devices)).pack(side="left")
        filters=tk.Frame(panel,bg=PANEL); filters.pack(fill="x",padx=14,pady=(0,10))
        lbl(filters,"Ara").pack(side="left"); self.search=tk.StringVar(); field(filters,self.search).pack(side="left",fill="x",expand=True,padx=9)
        self.group_filter=tk.StringVar(value="Tüm gruplar"); groups=["Tüm gruplar"]+sorted({d["group"] for d in self.devices})
        ttk.Combobox(filters,textvariable=self.group_filter,values=groups,state="readonly",width=20).pack(side="right")
        cols=("name","brand","group","address","method","port","channels","user","password","status")
        tablewrap=tk.Frame(panel,bg=PANEL); tablewrap.pack(fill="both",expand=True,padx=12,pady=(0,8))
        self.table=ttk.Treeview(tablewrap,columns=cols,show="headings",selectmode="extended")
        for k,t,w in zip(cols,("Cihaz adı","Marka","Grup","IP / Seri No","Bağlantı","RTSP","Kanal","Kullanıcı","Parola","Port durumu"),(175,95,95,150,100,55,55,85,100,110)):
            self.table.heading(k,text=t,command=lambda c=k:self.sort_column(c)); self.table.column(k,width=w,minwidth=45,stretch=k in ("name","address","status"),anchor="w")
        sy=ttk.Scrollbar(tablewrap,orient="vertical",command=self.table.yview); sx=ttk.Scrollbar(tablewrap,orient="horizontal",command=self.table.xview)
        self.table.configure(yscrollcommand=sy.set,xscrollcommand=sx.set); sy.pack(side="right",fill="y"); sx.pack(side="bottom",fill="x"); self.table.pack(fill="both",expand=True)
        self.table.tag_configure("odd",background="#f4f8fb"); self.table.bind("<Double-1>",lambda e:self.edit_selected())
        self.search.trace_add("write",lambda *_:self.refresh_table()); self.group_filter.trace_add("write",lambda *_:self.refresh_table())
        self.refresh_table()
        lbl(panel,"XML içe aktarımı parola çözmez. Önceden bilinen veya yetkili olarak yenilenen parolaları cihaz düzenleme ekranından girin.",fg=MUTED,wraplength=920,justify="left").pack(anchor="w",padx=14,pady=(0,10))
    def refresh_table(self):
        if not self.has_tab("devices"): return
        selected=set(self.table.selection())
        self.table.delete(*self.table.get_children())
        q=self.search.get().casefold().strip(); group=self.group_filter.get()
        for i,d in enumerate(self.devices):
            if group!="Tüm gruplar" and d["group"]!=group: continue
            if q and q not in " ".join(d[k] for k in ("name","group","host","serial","username","brand")).casefold(): continue
            addr=d["serial"] if d["method"]=="SN / P2P" else d["host"]
            values=(d["name"],d.get("brand","Dahua"),d["group"],addr,d["method"],d["rtsp_port"],d["channels"],d["username"],"●●●●●●" if d["password"] else "Gerekli",self.status.get(d["id"],"P2P envanter" if d["method"]=="SN / P2P" else "Test edilmedi"))
            self.table.insert("", "end",iid=d["id"],values=values,tags=("odd",) if i%2 else ())
        for id in selected:
            if self.table.exists(id): self.table.selection_add(id)
    def sort_column(self,col):
        rows=[(self.table.set(i,col),i) for i in self.table.get_children()]
        direction=getattr(self,"sort_dir",{}); reverse=direction.get(col,False)
        rows.sort(key=lambda x:int(x[0]) if col in ("port","channels") else x[0].casefold(),reverse=reverse)
        for n,(_,i) in enumerate(rows): self.table.move(i,"",n)
        direction[col]=not reverse; self.sort_dir=direction
    def edit_selected(self):
        sel=self.table.selection()
        if len(sel)!=1: mb.showinfo("Cihaz seçin","Düzenlenecek bir cihaz seçin.",parent=self.root); return
        DeviceDialog(self,self.get_device(sel[0]))
    def save_device(self,d,orig):
        if self.nvr.running or self.tours.running:raise ValueError("Cihaz bilgisi değiştirmeden önce NVR ve PTZ tur motorlarını durdurun.")
        old=copy.deepcopy(self.devices)
        if orig: self.devices[self.devices.index(orig)]=d
        else: self.devices.append(d)
        try: self.persist()
        except (ValueError,OSError): self.vault.data["devices"]=old; raise
        self.status.pop(d["id"],None); self.port_info.pop(d["id"],None); self.log_event("Envanter",d["name"],"Cihaz kaydedildi."); self.catalog_changed(reset_streams=bool(orig)); self.info("Cihaz kaydedildi.")
    def delete_selected(self):
        if self.nvr.running or self.tours.running:mb.showwarning("Cihaz sil","Önce NVR ve PTZ tur motorlarını durdurun.",parent=self.root);return
        ids=set(self.table.selection())
        if not ids: return
        if not mb.askyesno("Cihaz sil",f"{len(ids)} cihaz ve onlara bağlı planlar Zegan kasasından silinsin mi? Video dosyaları ve fiziksel cihaz ayarları silinmez.",parent=self.root): return
        old=copy.deepcopy(self.vault.data)
        self.vault.data["devices"]=[d for d in self.devices if d["id"] not in ids]
        self.vault.data["nvr_jobs"]=[j for j in self.vault.data["nvr_jobs"] if j["device"] not in ids]
        self.vault.data["ptz_tours"]=[j for j in self.vault.data["ptz_tours"] if j["device"] not in ids]
        for v in self.views: v["cells"]={s:c for s,c in v["cells"].items() if c["id"] not in ids}
        try: self.persist()
        except (OSError,ValueError) as e: self.vault.data=old; mb.showerror("Kasa",str(e)); return
        self.catalog_changed(reset_streams=True); self.info("Seçili cihazlar silindi.")
    def import_xml(self):
        path=fd.askopenfilename(parent=self.root,filetypes=[("Smart PSS XML","*.xml"),("Tüm dosyalar","*.*")])
        if not path:return
        old=copy.deepcopy(self.devices)
        try:
            incoming=read_smartpss(path); a,b=merge_devices(self.devices,incoming); self.persist()
            self.catalog_changed(); self.info(f"{a} cihaz aktarıldı; {b} yinelenen kayıt atlandı.")
            mb.showinfo("XML aktarımı",f"{a} yeni cihaz, {b} mevcut kayıt.\n\nEski parolalar aktarılmadı. Kanal sayısı varsayılan 1; cihazdan doğrulayıp düzenleyin. Orijinal XML değişmedi.",parent=self.root)
        except Exception as e:
            self.vault.data["devices"]=old
            mb.showerror("XML aktarımı","Dosya okunamadı veya kasa kaydedilemedi. XML biçimini ve dosya izinlerini kontrol edin.",parent=self.root)
    def save_csv(self):
        path=fd.asksaveasfilename(parent=self.root,defaultextension=".csv",filetypes=[("Excel uyumlu CSV","*.csv")],initialfile="Zegan_Cihaz_Envanteri.csv")
        if path:
            try: export_csv(path,self.devices); self.info("Parola içermeyen CSV kaydedildi.")
            except OSError as e: mb.showerror("CSV",str(e),parent=self.root)
    def test_selected(self):
        ids=self.table.selection()
        if not ids: mb.showinfo("Port testi","Önce cihaz seçin.",parent=self.root); return
        self.start_probe([d for d in self.devices if d["id"] in ids])
    def live_page(self):
        toolbar=tk.Frame(self.content,bg=PANEL,highlightbackground=BORDER,highlightthickness=1); toolbar.pack(fill="x",pady=(0,10))
        lbl(toolbar,"Görünüm").pack(side="left",padx=(12,4)); self.view_var=tk.StringVar()
        self.view_combo=ttk.Combobox(toolbar,textvariable=self.view_var,state="readonly",width=21,values=[v["name"] for v in self.views]); self.view_combo.current(min(self.view_index,len(self.views)-1)); self.view_combo.pack(side="left",padx=4,pady=8)
        self.view_combo.bind("<<ComboboxSelected>>",lambda e:self.choose_view())
        btn(toolbar,"＋ Sayfa",self.new_view).pack(side="left"); btn(toolbar,"Adlandır",self.rename_view).pack(side="left"); btn(toolbar,"Sayfayı sil",self.remove_view).pack(side="left")
        toolbar2=tk.Frame(self.content,bg=PANEL);toolbar2.pack(fill="x",pady=(0,8))
        lbl(toolbar2,"Düzen").pack(side="left",padx=(12,4)); self.layout_var=tk.StringVar(value=f"{self.views[self.view_index]['size']} × {self.views[self.view_index]['size']}")
        combo=ttk.Combobox(toolbar2,textvariable=self.layout_var,state="readonly",values=[f"{n} × {n}" for n in range(1,9)],width=7); combo.pack(side="left"); combo.bind("<<ComboboxSelected>>",lambda e:self.change_layout())
        btn(toolbar2,"▶ Başlat",self.start_view,True).pack(side="right",padx=8); btn(toolbar2,"■ Durdur",self.stop_view).pack(side="right")
        main=tk.Frame(self.content,bg=BG); main.pack(fill="both",expand=True)
        left=tk.Frame(main,bg=PANEL,width=278,highlightbackground=BORDER,highlightthickness=1); left.pack(side="left",fill="y",padx=(0,10)); left.pack_propagate(False)
        lbl(left,"Cihazlar ve kanallar",font=(UI_FONT,13,"bold")).pack(anchor="w",padx=12,pady=(14,9))
        self.live_search=tk.StringVar(); field(left,self.live_search).pack(fill="x",padx=10,pady=(0,8))
        self.live_tree=ttk.Treeview(left,show="tree",selectmode="browse"); self.live_tree.column("#0",width=250)
        scroll=ttk.Scrollbar(left,command=self.live_tree.yview); self.live_tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y"); self.live_tree.pack(fill="both",expand=True,padx=(8,0),pady=(0,8))
        self.live_search.trace_add("write",lambda *_:self.refresh_live_tree()); self.live_tree.bind("<<TreeviewSelect>>",lambda e:self.set_channel_default()); self.live_tree.bind("<Double-1>",lambda e:self.assign_selected())
        control=tk.Frame(left,bg=PANEL,padx=12,pady=10); control.pack(side="bottom",fill="x")
        self.channel=tk.StringVar(value="1"); self.stream=tk.StringVar(value="Alt akış")
        lbl(control,"Kanal numarası").pack(anchor="w"); field(control,self.channel).pack(fill="x",pady=(3,8))
        lbl(control,"Akış kalitesi").pack(anchor="w"); ttk.Combobox(control,textvariable=self.stream,values=("Alt akış","Ana akış"),state="readonly").pack(fill="x",pady=(3,8))
        btn(control,"Seçili kutuya ata ve oynat",self.assign_selected,True).pack(fill="x",pady=(4,4))
        btn(control,"Kutu atamasını kaldır",self.clear_slot).pack(fill="x")
        action=tk.Frame(self.content,bg=PANEL); action.pack(fill="x",pady=(8,0))
        for i,(text,command) in enumerate([("★ Favori",self.toggle_favorite),("Kanal adı",self.rename_channel),("Büyüt / Geri",self.toggle_focus),("Ses",self.toggle_audio),("PTZ",self.ptz_preset),("Fotoğraf",self.snapshot),("● Kayıt",self.start_record),("■ Kaydı durdur",self.stop_selected_record),("Tur",self.toggle_tour)]):
            btn(action,text,command,text=="● Kayıt").grid(row=i//5,column=i%5,sticky="ew",padx=1,pady=1)
        for i in range(5):action.columnconfigure(i,weight=1)
        self.screen=tk.Frame(main,bg=DARK); self.screen.pack(side="left",fill="both",expand=True)
        self.live_status=lbl(self.content,"Seçili kutu: 1",bg=BG,fg=MUTED,anchor="w"); self.live_status.pack(fill="x",pady=(7,0))
        self.refresh_live_tree(); self.render_view()
        if not self.engine.instance: self.info(self.engine.error)
    def refresh_live_tree(self):
        sel=self.live_tree.selection(); self.live_tree.delete(*self.live_tree.get_children())
        q=self.live_search.get().casefold(); groups={}; fav_root=None
        for d in sorted(self.devices,key=lambda d:(d["group"].casefold(),d["name"].casefold())):
            names=" ".join(d.get("channel_names",{}).values())
            if q and q not in (d["name"]+" "+d["group"]+" "+d["host"]+" "+d["serial"]+" "+names).casefold(): continue
            for c in d.get("favorite_channels",[]):
                if fav_root is None: fav_root=self.live_tree.insert("","end",text="★ Favori kanallar",open=True)
                self.live_tree.insert(fav_root,"end",iid=f"fav:{d['id']}:{c}",text=f"{d['name']} / {channel_title(d,c)}")
            g=d["group"]
            if g not in groups: groups[g]=self.live_tree.insert("","end",text=g,open=True)
            text=d["name"]+f"  ({d['channels']})"+(" • P2P" if d["method"]=="SN / P2P" else "")
            self.live_tree.insert(groups[g],"end",iid=d["id"],text=text)
        if sel and self.live_tree.exists(sel[0]): self.live_tree.selection_set(sel[0])
    def live_selection(self):
        sel=self.live_tree.selection()
        if not sel:return None,None
        key=sel[0]
        if key.startswith("fav:"):
            _,id,c=key.split(":");return self.get_device(id),int(c)
        d=self.get_device(key)
        if not d:return None,None
        try:return d,int(self.channel.get())
        except ValueError:return d,0
    def set_channel_default(self):
        sel=self.live_tree.selection()
        if not sel:return
        key=sel[0]
        if key.startswith("fav:"):self.channel.set(key.split(":")[-1])
        elif self.get_device(key):self.channel.set("1")
    def choose_view(self):
        self.zoom_slot=None; self.stop_all(); self.view_index=self.view_combo.current(); self.selected_slot=0
        self.layout_var.set(f"{self.views[self.view_index]['size']} × {self.views[self.view_index]['size']}"); self.render_view()
    def new_view(self):
        name=sd.askstring("Yeni görünüm","Görünüm adı:",parent=self.root)
        if not name or not name.strip(): return
        if any(v["name"]==name.strip() for v in self.views): mb.showwarning("Görünüm","Bu ad zaten kullanılıyor."); return
        self.views.append({"name":name.strip(),"size":2,"cells":{}})
        self.persist(); self.cancel_tour();self.stop_all();self.view_index=len(self.views)-1;self.zoom_slot=None;self.selected_slot=0;self.rebuild_module("live")
    def rename_view(self):
        v=self.views[self.view_index]
        name=sd.askstring("Görünümü adlandır","Yeni ad:",initialvalue=v["name"],parent=self.root)
        if name and name.strip() and not any(x is not v and x["name"]==name.strip() for x in self.views):
            v["name"]=name.strip(); self.persist(); self.view_combo.configure(values=[v["name"] for v in self.views]);self.view_combo.current(self.view_index)
    def remove_view(self):
        if len(self.views)==1: mb.showinfo("Görünüm","En az bir görünüm kalmalıdır."); return
        if mb.askyesno("Görünüm","Bu görünümün yerleşimi silinsin mi?",parent=self.root):
            self.cancel_tour();self.stop_all();self.views.pop(self.view_index); self.view_index=max(0,self.view_index-1); self.persist();self.zoom_slot=None;self.selected_slot=0;self.rebuild_module("live")
    def change_layout(self):
        self.zoom_slot=None; self.stop_all(); size=int(self.layout_var.get().split()[0]); self.views[self.view_index]["size"]=size; self.selected_slot=0; self.persist(); self.render_view()
        self.info("Düzen değişti. Küçültülen görünümün gizli kutuları korunur.")
    def render_view(self):
        self.stop_all(); clear(self.screen); self.frames={}; self.labels={}; self.tiles={}
        size=1 if self.zoom_slot is not None else self.views[self.view_index]["size"]
        for j in range(8):
            self.screen.grid_columnconfigure(j,weight=1 if j<size else 0,uniform="camera" if j<size else "")
            self.screen.grid_rowconfigure(j,weight=1 if j<size else 0,uniform="camera" if j<size else "")
        for pos,i in enumerate([self.zoom_slot] if self.zoom_slot is not None else range(size*size)):
            tile=tk.Frame(self.screen,bg=TILE,highlightbackground="#355369",highlightthickness=2)
            tile.grid(row=pos//size,column=pos%size,sticky="nsew",padx=2,pady=2)
            title=lbl(tile,"",bg=TILE,fg="#e3eef8",anchor="w",font=(UI_FONT,9,"bold"),padx=5)
            title.pack(fill="x")
            f=tk.Frame(tile,bg="#0d1720"); f.pack(fill="both",expand=True); f.pack_propagate(False)
            self.frames[i]=f; self.labels[i]=title; self.tiles[i]=tile
            for widget in (tile,title,f):
                widget.bind("<Button-1>",lambda e,n=i:self.select_slot(n)); widget.bind("<Double-1>",lambda e:self.toggle_focus())
            self.update_tile(i)
        self.select_slot(self.zoom_slot if self.zoom_slot is not None else min(self.selected_slot,size*size-1))
    def select_slot(self,n):
        self.selected_slot=n
        for i,w in self.tiles.items(): w.configure(highlightbackground=CYAN if i==n else "#355369")
        self.live_status.configure(text=f"Seçili kutu: {n+1}   •   Kamera sayısına lisans kotası yok; aktif sayfada en fazla 64 kutu.")
    def update_tile(self,i,status=None):
        cell=self.views[self.view_index]["cells"].get(str(i))
        text=f"{i+1:02d}   "
        if cell:
            d=self.get_device(cell["id"]); text+=(d["name"] if d else "Cihaz yok")+" / "+(channel_title(d,cell["channel"]) if d else f"K{cell['channel']}")
        else: text+="Kamera seçin"
        if status: text+="  ·  "+status
        if cell and (cell["id"],cell["channel"]) in self.recordings: text+=" ● REC"
        self.labels[i].configure(text=text)
    def assign_selected(self):
        d,c=self.live_selection()
        if not d: mb.showinfo("Kamera seçin","Cihaz veya favori kanal seçin.",parent=self.root); return
        try:
            if not 1<=c<=d["channels"]: raise ValueError(f"Kanal 1–{d['channels']} arasında olmalı.")
            stream=1 if self.stream.get()=="Alt akış" else 0
            rtsp_url(d,c,stream)
        except ValueError as e: mb.showwarning("Kamera",str(e),parent=self.root); return
        self.views[self.view_index]["cells"][str(self.selected_slot)]={"id":d["id"],"channel":c,"stream":stream}
        self.persist(); self.play_slot(self.selected_slot)
    def play_slot(self,i):
        cell=self.views[self.view_index]["cells"].get(str(i))
        if not cell:return
        self.stop_slot(i)
        try:
            d=self.get_device(cell["id"])
            url=rtsp_url(d,cell["channel"],cell["stream"])
            self.players[i]=self.engine.new(self.frames[i],url); self.last_states.pop(i,None)
            self.update_tile(i,"Bağlanıyor")
        except (ValueError,RuntimeError):
            self.update_tile(i,"Bağlantı ayarlarını kontrol edin")
            self.info(self.engine.error or "Kamera başlatılamadı; RTSP adresi, kullanıcı, parola ve kanal bilgilerini kontrol edin.")
        except Exception:
            self.update_tile(i,"Oynatma hatası"); self.info("VLC oynatma başlatılamadı.")
    def start_view(self):
        if not self.engine.instance: mb.showwarning("VLC",self.engine.error,parent=self.root); return
        count=0
        for i in self.frames:
            if str(i) in self.views[self.view_index]["cells"]:
                self.play_slot(i); count+=1
        self.info(f"{count} atama başlatıldı." if count else "Bu görünümde kamera ataması yok.")
    def stop_slot(self,i):
        p=self.players.pop(i,None); self.last_states.pop(i,None)
        if p:self.engine.stop(p)
        if self.has_tab("live") and i in self.labels: self.update_tile(i)
    def stop_all(self):
        for i in list(self.players): self.stop_slot(i)
    def clear_slot(self):
        self.stop_slot(self.selected_slot); self.views[self.view_index]["cells"].pop(str(self.selected_slot),None); self.persist(); self.update_tile(self.selected_slot)
    def snapshot(self):
        p=self.players.get(self.selected_slot)
        if not p: mb.showinfo("Ekran görüntüsü","Seçili kutuda aktif yayın yok.",parent=self.root); return
        path=fd.asksaveasfilename(parent=self.root,defaultextension=".png",filetypes=[("PNG","*.png")],initialfile="Zegan_"+datetime.now().strftime("%Y%m%d_%H%M%S")+".png")
        if path:
            try:
                if p.video_take_snapshot(0,path,0,0)!=0: raise RuntimeError()
                self.info("Ekran görüntüsü kaydedildi.")
            except Exception: mb.showerror("Ekran görüntüsü","Kamera görüntüsü alınamadı.",parent=self.root)
    def file_page(self):
        toolbar=tk.Frame(self.content,bg=PANEL); toolbar.pack(fill="x",pady=(0,10))
        btn(toolbar,"Video aç",self.open_local,True).pack(side="left",padx=9,pady=9)
        btn(toolbar,"Kayıt kitaplığı",self.record_library).pack(side="left"); btn(toolbar,"Aktif kayıtlar",self.active_record_dialog).pack(side="left")
        btn(toolbar,"⏵ / ⏸",self.toggle_local).pack(side="left")
        btn(toolbar,"■ Durdur",self.stop_local).pack(side="left")
        self.file_title=lbl(toolbar,"Yerel video seçilmedi",fg=MUTED); self.file_title.pack(side="left",padx=12)
        self.local_frame=tk.Frame(self.content,bg="#0b1520"); self.local_frame.pack(fill="both",expand=True)
        self.time_var=tk.DoubleVar(value=0)
        f=tk.Frame(self.content,bg=PANEL); f.pack(fill="x",pady=(8,0))
        self.time_label=lbl(f,"00:00 / 00:00",fg=MUTED); self.time_label.pack(side="right",padx=14)
        self.seek=ttk.Scale(f,from_=0,to=1000,orient="horizontal",variable=self.time_var); self.seek.pack(side="left",fill="x",expand=True,padx=12,pady=13); self.seeking=False
        self.seek.bind("<ButtonPress-1>",lambda e:setattr(self,"seeking",True)); self.seek.bind("<ButtonRelease-1>",self.seek_local)
        if not self.engine.instance:self.info(self.engine.error)
        else:self.info("Bu ekran bilgisayardaki kayıt dosyalarını oynatır; NVR arşiv araması değildir.")
    def open_local(self):
        path=fd.askopenfilename(parent=self.root,filetypes=[("Video","*.mp4 *.avi *.mkv *.mov *.ts *.dav"),("Tüm dosyalar","*.*")])
        if not path:return
        self.stop_local()
        try:
            self.local_player=self.engine.new(self.local_frame,path,local=True); self.file_title.configure(text=Path(path).name); self.info("Yerel dosya oynatılıyor.")
        except Exception: mb.showerror("Yerel kayıt",self.engine.error or "Dosya oynatılamadı.",parent=self.root)
    def toggle_local(self):
        if self.local_player:
            try:self.local_player.pause()
            except Exception:pass
    def stop_local(self):
        if self.local_player:
            self.engine.stop(self.local_player); self.local_player=None
        if self.has_tab("playback") and self.playback_mode and hasattr(self,"time_var"):
            try:self.time_var.set(0); self.time_label.configure(text="00:00 / 00:00"); self.file_title.configure(text="Uzak arşiv hazır" if self.playback_mode=="archive" else "Yerel video seçilmedi")
            except tk.TclError:pass
    def seek_local(self,event):
        self.seeking=False
        if self.local_player:
            try:self.local_player.set_position(self.time_var.get()/1000)
            except Exception:pass
    def settings_page(self):
        panel=tk.Frame(self.content,bg=PANEL,padx=24,pady=22,highlightbackground=BORDER,highlightthickness=1); panel.pack(fill="x")
        lbl(panel,"Şifreli cihaz kasası",font=(UI_FONT,16,"bold")).pack(anchor="w")
        lbl(panel,"AES-256-GCM / scrypt • Ana parola olmadan yedek açılamaz.",fg=MUTED).pack(anchor="w",pady=(5,15))
        lbl(panel,str(self.vault.path),fg=MUTED,wraplength=900,justify="left").pack(anchor="w",pady=(0,15))
        f=tk.Frame(panel,bg=PANEL); f.pack(anchor="w")
        btn(f,"Şifreli yedek al",self.backup,True).pack(side="left",padx=(0,8))
        btn(f,"Yedekten geri yükle",self.restore).pack(side="left",padx=4)
        btn(f,"Ana parolayı değiştir",self.change_password).pack(side="left",padx=4)
        tools=tk.Frame(panel,bg=PANEL);tools.pack(anchor="w",pady=(10,0))
        btn(tools,"Veri klasörünü aç",self.open_data_folder).pack(side="left",padx=(0,8))
        btn(tools,"Sistem tanılama",self.show_diagnostics).pack(side="left")
        p=tk.Frame(self.content,bg=PANEL,padx=24,pady=22,highlightbackground=BORDER,highlightthickness=1); p.pack(fill="x",pady=15)
        lbl(p,"Bağlantı ve uyumluluk",font=(UI_FONT,16,"bold")).pack(anchor="w")
        for line in ("VLC altyapısı: "+("Hazır" if self.engine.instance else "Kurulu değil veya başlatılamadı"),"IP / DNS: Dahua, Hikvision, Uniview ve özel RTSP yayın yolu", "SN / P2P: Envanter; P2P SDK bağlantısı henüz yok", "Görünüm: Sayfa başına 1–64 kutu, ek cihaz ve görünüm için lisans sınırı yok", "Uzak arşiv: alarm/kayıt indeksi olmadan, cihaz destekliyorsa RTSP tarih aralığı oynatma (deneysel).", "PTZ: ONVIF profil/ön ayar tur planları ve Dahua CGI tekli ön ayar (deneysel). P2P SDK bağlantısı henüz yok."):
            lbl(p,line,fg=MUTED,wraplength=900,justify="left").pack(anchor="w",pady=3)
    def open_data_folder(self):
        try:open_directory(DATA)
        except OSError:mb.showerror("Veri klasörü","Klasör açılamadı.",parent=self.root)
    def show_diagnostics(self):
        report=diagnostics(self.engine,self.root,DATA)
        mb.showinfo("Sistem tanılama",report,parent=self.root)
        if mb.askyesno("Tanılama","Parola veya cihaz adresi içermeyen rapor metin dosyası olarak kaydedilsin mi?",parent=self.root):
            path=fd.asksaveasfilename(parent=self.root,defaultextension=".txt",initialfile="ZeganVision_Tanilama.txt",filetypes=[("Metin","*.txt")])
            if path:
                try:Path(path).write_text(report+"\n",encoding="utf-8");self.info("Tanılama raporu kaydedildi.")
                except OSError:mb.showerror("Tanılama","Rapor kaydedilemedi.",parent=self.root)
    def backup(self):
        path=fd.asksaveasfilename(parent=self.root,defaultextension=".zgv",filetypes=[("Şifreli yedek","*.zgv")],initialfile="Zegan_YYYYAA_GG.zgv".replace("YYYYAA_GG",datetime.now().strftime("%Y%m%d")))
        if path:
            try:self.vault.backup(path); self.info("Şifreli yedek kaydedildi.")
            except (OSError,ValueError) as e:mb.showerror("Yedek",str(e))
    def restore(self):
        path=fd.askopenfilename(parent=self.root,filetypes=[("Şifreli yedek","*.zgv")])
        if not path:return
        password=sd.askstring("Yedek","Yedeğin ana parolası:",show="●",parent=self.root)
        if password is None:return
        try:
            data=upgrade_data(decrypt(Path(path).read_bytes(),password))
            foreign=foreign_record_folder(data["nvr"]["folder"])
            if foreign:
                if not mb.askyesno("Kayıt klasörü","Yedekteki NVR klasörü diğer işletim sistemine ait. Bu bilgisayarda varsayılan NVR klasörüne geçilsin mi?",parent=self.root):return
                data["nvr"]["folder"]=""
            if not mb.askyesno("Geri yükle",f"Mevcut {len(self.devices)} cihaz ve görünüm kayıtları {len(data['devices'])} cihazlık yedekle değiştirilecek. Önce mevcut kasanızı yedeklemeniz önerilir. Devam edilsin mi?",parent=self.root):return
            self.nvr_stop(); self.stop_all_records(); self.stop_monitor();self.cancel_tour();self.stop_all();self.stop_local();self.cancel_port_scan(); old=self.vault.data; self.vault.data=data
            try:self.persist()
            except Exception:self.vault.data=old; raise
            self.status={}; self.port_info={}; self.view_index=0
            for k in list(self.tabs.keys):
                if k!="home":self.close_tab(k)
            self.switch("devices"); self.info("Şifreli yedek geri yüklendi.")
        except (OSError,ValueError) as e:mb.showerror("Geri yükleme",str(e),parent=self.root)
    def change_password(self):
        old=sd.askstring("Ana parola","Mevcut ana parola:",show="●",parent=self.root)
        if old is None:return
        if old!=self.vault.password:mb.showwarning("Ana parola","Mevcut ana parola yanlış.");return
        new=sd.askstring("Ana parola","Yeni ana parola (en az 10 karakter):",show="●",parent=self.root)
        if new is None:return
        repeat=sd.askstring("Ana parola","Yeni ana parola tekrar:",show="●",parent=self.root)
        if new!=repeat or len(new)<10:mb.showwarning("Ana parola","Parolalar eşleşmiyor veya çok kısa.");return
        self.vault.password=new
        try:self.persist();self.info("Ana parola değiştirildi. Eski yedekler eski ana parolayı kullanmaya devam eder.")
        except OSError as e:self.vault.password=old;mb.showerror("Kasa",str(e))
    def selected_device(self):
        sel=self.table.selection()
        if len(sel)!=1: mb.showinfo("Cihaz","Bir cihaz seçin.",parent=self.root);return None
        return self.get_device(sel[0])
    def advanced_device(self):
        d=self.selected_device()
        if not d:return
        w=tk.Toplevel(self.root); w.title("Gelişmiş cihaz ayarları"); w.transient(self.root);w.grab_set();w.configure(bg=PANEL);icon_window(w)
        form=tk.Frame(w,bg=PANEL,padx=20,pady=18);form.pack(fill="both",expand=True)
        lbl(form,d["name"],font=(UI_FONT,16,"bold")).grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,12))
        fields=[("brand","Marka"),("device_kind","Aygıt türü"),("model","Model / açıklama"),("live_path","Özel RTSP yolu"),("archive_mode","Dahua arşiv türü"),("web_scheme","Web protokolü"),("web_port","Web portu"),("onvif_scheme","ONVIF protokolü"),("onvif_port","ONVIF portu"),("onvif_path","ONVIF servis yolu")]
        variables={}
        for i,(key,title) in enumerate(fields,1):
            lbl(form,title).grid(row=i,column=0,sticky="w",padx=(0,10),pady=3);v=variables[key]=tk.StringVar(value=str(d.get(key,"")))
            options={"brand":BRANDS,"device_kind":DEVICE_KINDS,"archive_mode":ARCHIVE_MODES,"web_scheme":("https","http"),"onvif_scheme":("https","http")}; control=ttk.Combobox(form,textvariable=v,values=options[key],state="readonly") if key in options else field(form,v)
            control.grid(row=i,column=1,sticky="ew",pady=3,ipadx=5,ipady=2)
        form.columnconfigure(1,minsize=310)
        lbl(form,"Seçilen marka varsayılan yayın yolunu belirler. Özel RTSP yolu isteğe bağlıdır; ONVIF port/protokolü cihazla eşleşmelidir. HTTP yalnızca güvenilir yerel/VPN ağda.",fg=MUTED,wraplength=490,justify="left").grid(row=11,column=0,columnspan=2,sticky="w",pady=8)
        def save():
            new=copy.deepcopy(d)
            try:
                for k,v in variables.items():new[k]=int(v.get()) if k in ("web_port","onvif_port") else v.get().strip()
                validate_extension(new); self.save_device(new,d); w.destroy()
            except (ValueError,OSError) as e:mb.showerror("Ayarlar",str(e),parent=w)
        btn(form,"Kaydet",save,True).grid(row=12,column=1,sticky="e")
    def open_device_web(self):
        d=self.selected_device()
        if not d:return
        try:
            url=web_url(d)
            if d.get("web_scheme")=="http" and not mb.askyesno("HTTP bağlantısı","Şifreli olmayan HTTP yalnızca güvenilir yerel ağ/VPN üzerinden kullanılmalıdır. Tarayıcıda açayım mı?",parent=self.root):return
            webbrowser.open(url);self.info("Cihaz web arayüzü açılıyor. Kullanıcı adı ve parola gönderilmedi.")
        except ValueError as e:mb.showwarning("Web arayüzü",str(e),parent=self.root)
    def log_event(self,kind,device,detail):
        add_event(self.vault.data,kind,device,detail);self.events_dirty=True
    def start_probe(self,devices):
        if self.probe_running:self.info("Bağlantı testi zaten çalışıyor.");return
        jobs=[(d["id"],d["host"],d["rtsp_port"]) for d in devices if d["method"]=="IP / DNS"]
        if not jobs:self.info("IP / DNS kaydı yok. P2P seri numarası test edilmez.");return
        self.probe_running=True
        def work():
            def one(j):
                id,host,port=j
                state,ms=probe_port(host,port)
                self.probe_results.put((id,host,port,state,ms))
            try:
                with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(one,jobs))
            finally:self.probe_results.put(None)
        threading.Thread(target=work,daemon=True).start();self.info(f"{len(jobs)} kayıt için RTSP port testi başladı. Kimlik doğrulama yapılmaz.")
    def stop_monitor(self):
        if self.monitor_id is not None:
            try:self.root.after_cancel(self.monitor_id)
            except tk.TclError:pass
        self.monitor_id=None;self.monitor_due=False
    def toggle_monitor(self):
        if self.monitor_due:
            self.stop_monitor();self.info("Periyodik port testi durduruldu.");self.update_events();return
        seconds=sd.askinteger("Bağlantı takibi","Kontrol aralığı (saniye, en az 60):",initialvalue=120,minvalue=60,maxvalue=3600,parent=self.root)
        if not seconds:return
        if not mb.askyesno("Bağlantı takibi","Yalnızca kayıtlı ve yetkili IP/DNS cihazlarının RTSP portları periyodik olarak kontrol edilecek. Başlatılsın mı?",parent=self.root):return
        self.monitor_due=True
        def renew():
            self.monitor_id=None
            if self.monitor_due:
                self.start_probe(self.devices); self.monitor_id=self.root.after(seconds*1000,renew)
        renew();self.update_events()
    def events_page(self):
        top=tk.Frame(self.content,bg=PANEL,padx=12,pady=10);top.pack(fill="x",pady=(0,10))
        btn(top,"Şimdi kontrol et",lambda:self.start_probe(self.devices),True).pack(side="left"); self.monbtn=btn(top,"Periyodik kontrol",self.toggle_monitor);self.monbtn.pack(side="left");btn(top,"Olay CSV",self.export_events).pack(side="right")
        self.health_label=lbl(self.content,"",bg=BG,font=(UI_FONT,12,"bold"),anchor="w");self.health_label.pack(fill="x",pady=(0,8))
        f=tk.Frame(self.content,bg=PANEL);f.pack(fill="both",expand=True)
        self.health_table=ttk.Treeview(f,columns=("name","type","status","latency"),show="headings",height=7)
        for k,t,w in (("name","Cihaz",220),("type","Bağlantı",120),("status","Son port durumu",160),("latency","TCP yanıtı",105)):
            self.health_table.heading(k,text=t);self.health_table.column(k,width=w,stretch=k=="name")
        sb=ttk.Scrollbar(f,command=self.health_table.yview);self.health_table.configure(yscrollcommand=sb.set);sb.pack(side="right",fill="y");self.health_table.pack(fill="both",expand=True)
        lbl(self.content,"Olay günlüğü • son 2.000 kayıt",font=(UI_FONT,13,"bold"),bg=BG).pack(anchor="w",pady=(12,5))
        e=tk.Frame(self.content,bg=PANEL);e.pack(fill="both",expand=True)
        self.event_table=ttk.Treeview(e,columns=("time","type","device","detail"),show="headings",height=8)
        for k,t,w in (("time","Zaman",150),("type","Tür",100),("device","Cihaz",150),("detail","Açıklama",340)):
            self.event_table.heading(k,text=t);self.event_table.column(k,width=w,stretch=k=="detail")
        sb=ttk.Scrollbar(e,command=self.event_table.yview);self.event_table.configure(yscrollcommand=sb.set);sb.pack(side="right",fill="y");self.event_table.pack(fill="both",expand=True)
        self.update_events()
    def update_events(self):
        if not self.has_tab("events"):return
        self.monbtn.configure(text="Periyodik kontrolü durdur" if self.monitor_due else "Periyodik kontrol başlat")
        states=[self.port_info.get(d["id"],("",None))[0] for d in self.devices]
        self.health_label.configure(text=f"Port açık: {states.count('Port açık')}    •    Ulaşılamadı: {states.count('Ulaşılamadı')}    •    Test dışı: {len(states)-states.count('Port açık')-states.count('Ulaşılamadı')}")
        self.health_table.delete(*self.health_table.get_children())
        for d in self.devices:
            s,ms=self.port_info.get(d["id"],("P2P envanter" if d["method"]=="SN / P2P" else "Test edilmedi",None))
            self.health_table.insert("","end",values=(d["name"],d["method"],s,f"{ms} ms" if ms is not None else "—"))
        self.event_table.delete(*self.event_table.get_children())
        for e in reversed(self.vault.data.get("events",[])):
            self.event_table.insert("","end",values=(e["time"],e["type"],e["device"],e["detail"]))
    def export_events(self):
        path=fd.asksaveasfilename(parent=self.root,defaultextension=".csv",filetypes=[("CSV","*.csv")],initialfile="Zegan_Olaylar.csv")
        if not path:return
        try:
            def clean(s):return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
            with open(path,"w",encoding="utf-8-sig",newline="") as f:
                w=csv.writer(f,delimiter=";");w.writerow(["Zaman","Tür","Cihaz","Açıklama"])
                for e in self.vault.data["events"]:w.writerow([clean(e[k]) for k in ("time","type","device","detail")])
            self.info("Olay CSV kaydedildi.")
        except OSError as e:mb.showerror("CSV",str(e),parent=self.root)
    def toggle_favorite(self):
        d,c=self.live_selection()
        if not d or not 1<=c<=d["channels"]:mb.showinfo("Favori","Cihaz ve geçerli bir kanal seçin.",parent=self.root);return
        arr=d.setdefault("favorite_channels",[])
        if c in arr:arr.remove(c);status="Favoriden çıkarıldı."
        else:arr.append(c);status="Favorilere eklendi."
        self.persist();self.refresh_live_tree();self.info(status)
    def rename_channel(self):
        d,c=self.live_selection()
        if not d or not 1<=c<=d["channels"]:mb.showinfo("Kanal adı","Cihaz ve geçerli bir kanal seçin.",parent=self.root);return
        name=sd.askstring("Kanal adı","Yeni kanal adı:",initialvalue=channel_title(d,c),parent=self.root)
        if name is None:return
        if name.strip():d.setdefault("channel_names",{})[str(c)]=name.strip()
        else:d.setdefault("channel_names",{}).pop(str(c),None)
        self.persist();self.refresh_live_tree()
        for i in self.labels:self.update_tile(i)
    def toggle_focus(self):
        if self.page!="live":return
        if self.zoom_slot is None:
            self.cancel_tour()
            self.prezoom_active=list(self.players);self.zoom_slot=self.selected_slot;self.render_view()
            if str(self.zoom_slot) in self.views[self.view_index]["cells"]:self.play_slot(self.zoom_slot)
        else:
            self.zoom_slot=None;self.render_view()
            for i in getattr(self,"prezoom_active",[]):
                if i in self.frames:self.play_slot(i)
    def toggle_audio(self):
        p=self.players.get(self.selected_slot)
        if not p:self.info("Önce bir aktif kamera seçin.");return
        try:
            on=bool(p.audio_get_mute())
            for pl in self.players.values():pl.audio_set_mute(True)
            p.audio_set_mute(not on)
            self.info("Seçili kamera sesi açıldı." if on else "Seçili kamera sesi kapatıldı.")
        except Exception:self.info("Ses kontrolü desteklenmiyor.")
    def cancel_tour(self):
        if self.tour_id is not None:
            try:self.root.after_cancel(self.tour_id)
            except tk.TclError:pass
        self.tour_id=None;self.tour_interval=0
    def stop_view(self):
        self.cancel_tour();self.stop_all();self.info("Görünüm durduruldu.")
    def toggle_tour(self):
        if self.tour_interval:self.cancel_tour();self.info("Görünüm turu durduruldu.");return
        if len(self.views)<2:mb.showinfo("Görünüm turu","En az iki görünüm oluşturun.",parent=self.root);return
        seconds=sd.askinteger("Görünüm turu","Sayfa başına saniye:",initialvalue=15,minvalue=5,maxvalue=600,parent=self.root)
        if not seconds:return
        if self.zoom_slot is not None:self.zoom_slot=None;self.render_view()
        self.tour_interval=seconds
        self.start_view()
        def next_page():
            if self.page!="live" or not self.tour_interval:return
            self.view_combo.current((self.view_index+1)%len(self.views));self.choose_view();self.start_view();self.tour_id=self.root.after(self.tour_interval*1000,next_page)
        self.tour_id=self.root.after(seconds*1000,next_page);self.info(f"Görünüm turu başladı ({seconds} saniye).")
    def archive_page(self):
        top=tk.Frame(self.content,bg=PANEL,padx=12,pady=12);top.pack(fill="x",pady=(0,9))
        self.archive_devices=[d for d in self.devices if d["method"]=="IP / DNS"]
        self.archive_combo=ttk.Combobox(top,values=[f"{d['name']} · {d['host']}" for d in self.archive_devices],state="readonly",width=29)
        if self.archive_devices:self.archive_combo.current(0)
        lbl(top,"Cihaz").grid(row=0,column=0,padx=(0,5),sticky="w");self.archive_combo.grid(row=0,column=1,sticky="ew",padx=(0,12))
        lbl(top,"Kanal").grid(row=0,column=2,sticky="w");self.archive_channel=tk.StringVar(value="1");ttk.Entry(top,textvariable=self.archive_channel,width=7).grid(row=0,column=3,padx=5,sticky="w")
        lbl(top,"Saat türü").grid(row=0,column=4,sticky="w");self.archive_basis=tk.StringVar(value="Cihaz yerel saati");ttk.Combobox(top,textvariable=self.archive_basis,values=("Cihaz yerel saati","UTC"),state="readonly",width=16).grid(row=0,column=5)
        now=datetime.now().replace(microsecond=0)
        self.archive_start=tk.StringVar(value=(now-timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"));self.archive_end=tk.StringVar(value=now.strftime("%Y-%m-%d %H:%M:%S"))
        lbl(top,"Başlangıç").grid(row=1,column=0,sticky="w",pady=(8,2));field(top,self.archive_start).grid(row=1,column=1,sticky="ew",padx=(0,12))
        lbl(top,"Bitiş").grid(row=1,column=2,sticky="w");field(top,self.archive_end).grid(row=1,column=3,columnspan=3,sticky="ew",padx=5)
        btn(top,"Arşivi oynat",self.open_archive,True).grid(row=2,column=1,sticky="w",pady=(8,2))
        btn(top,"Durdur",self.stop_local).grid(row=2,column=2,sticky="w")
        btn(top,"⏵ / ⏸",self.toggle_local).grid(row=2,column=3,sticky="w")
        self.archive_state=lbl(top,"Durum: Hazır",fg=MUTED);self.archive_state.grid(row=2,column=4,columnspan=2,sticky="e")
        top.columnconfigure(1,weight=1)
        self.file_title=lbl(self.content,"Uzak arşiv • tarih biçimi YYYY-AA-GG SS:DD:SS • en fazla 24 saat",bg=BG,fg=MUTED);self.file_title.pack(anchor="w",pady=(0,6))
        self.local_frame=tk.Frame(self.content,bg="#0b1520");self.local_frame.pack(fill="both",expand=True)
        self.time_var=tk.DoubleVar(value=0);f=tk.Frame(self.content,bg=PANEL);f.pack(fill="x",pady=(8,0));self.time_label=lbl(f,"00:00 / 00:00",fg=MUTED);self.time_label.pack(side="right",padx=14)
        self.seek=ttk.Scale(f,from_=0,to=1000,orient="horizontal",variable=self.time_var);self.seek.pack(side="left",fill="x",expand=True,padx=12,pady=13);self.seeking=False
        self.seek.bind("<ButtonPress-1>",lambda e:setattr(self,"seeking",True));self.seek.bind("<ButtonRelease-1>",self.seek_local)
        self.info("Deneysel üretici RTSP arşiv oynatma. Kayıt indeksi, alarm araması veya gerçek doluluk zaman çizgisi yoktur.")
    def open_archive(self):
        n=self.archive_combo.current()
        if n<0:mb.showinfo("Uzak arşiv","IP/DNS cihazı seçin.",parent=self.root);return
        d=self.archive_devices[n]
        try:
            c=int(self.archive_channel.get());uri=archive_url(d,c,self.archive_start.get(),self.archive_end.get(),self.archive_basis.get())
            self.stop_local();self.local_player=self.engine.new(self.local_frame,uri);self.local_player.audio_set_mute(False)
            self.file_title.configure(text=f"{d['name']} / Kanal {c} • {self.archive_start.get()} — {self.archive_end.get()}");self.archive_state.configure(text="Durum: Bağlanıyor")
            self.log_event("Arşiv",d["name"],f"Kanal {c} için arşiv oynatma isteği.");self.info("Arşiv oynatma istendi; kayıt ve model desteği cihazdan doğrulanmalıdır.")
        except ValueError as e:mb.showwarning("Arşiv",str(e),parent=self.root)
        except Exception:mb.showwarning("Arşiv",self.engine.error or "Arşiv oynatıcısı başlatılamadı.",parent=self.root)
    def start_record(self):
        cell=self.views[self.view_index]["cells"].get(str(self.selected_slot))
        if not cell:mb.showinfo("Yerel kayıt","Kamera kutusuna bir kanal atayın.",parent=self.root);return
        d=self.get_device(cell["id"]);c=cell["channel"];key=(d["id"],c)
        if key in self.recordings:self.info("Bu kanal zaten yerel kayıt için açık.");return
        if not mb.askyesno("Yerel kayıt",f"{d['name']} / Kanal {c} için ayrı RTSP oturumu ile bilgisayara kayıt başlatılsın mı? Kayıt klasörü: {self.record_folder}",parent=self.root):return
        try:
            uri=rtsp_url(d,c,cell["stream"]);path=safe_record_path(self.record_folder,c)
            if shutil.disk_usage(path.parent).free<1024**3:raise ValueError("Kayıt için en az 1 GB boş alan gerekli.")
            p=self.engine.record(uri,path)
            self.recordings[key]={"player":p,"path":path,"name":d["name"],"channel":c,"started":time.monotonic(),"confirmed":False}
            self.update_tile(self.selected_slot);self.info("Yerel kayıt oturumu isteniyor; dosya veri alana kadar kayıt doğrulanmaz.")
        except (ValueError,OSError,RuntimeError) as e:mb.showwarning("Yerel kayıt",str(e),parent=self.root)
        except Exception:mb.showwarning("Yerel kayıt","VLC kayıt oturumu başlatılamadı.",parent=self.root)
    def stop_record(self,key,reason="Kullanıcı durdurdu"):
        rec=self.recordings.pop(key,None)
        if not rec:return
        self.engine.stop(rec["player"])
        try:size=rec["path"].stat().st_size
        except OSError:size=0
        self.log_event("Yerel kayıt",rec["name"],f"Kanal {rec['channel']}: {reason}. Dosya: {size:,} bayt." if size else f"Kanal {rec['channel']}: {reason}; veri oluşmadı.")
        if self.has_tab("live") and hasattr(self,"labels"):
            for i in self.labels:self.update_tile(i)
        self.info(f"Kayıt durdu • {size:,} bayt." if size else "Kayıt durdu; video verisi oluşmadı.")
    def stop_selected_record(self):
        cell=self.views[self.view_index]["cells"].get(str(self.selected_slot))
        if cell:self.stop_record((cell["id"],cell["channel"]))
    def stop_all_records(self):
        for key in list(self.recordings):self.stop_record(key)
    def active_record_dialog(self):
        w=tk.Toplevel(self.root);w.title("Aktif yerel kayıtlar");w.transient(self.root);w.configure(bg=PANEL);icon_window(w);w.geometry("700x380");w.grab_set()
        f=tk.Frame(w,bg=PANEL,padx=12,pady=12);f.pack(fill="both",expand=True)
        table=ttk.Treeview(f,columns=("device","channel","state"),show="headings")
        for k,t in (("device","Cihaz"),("channel","Kanal"),("state","Durum")):table.heading(k,text=t)
        table.pack(fill="both",expand=True);keys={}
        def refresh():
            if not w.winfo_exists():return
            selected=table.selection();table.delete(*table.get_children());keys.clear()
            for i,(key,rec) in enumerate(self.recordings.items()):
                iid=str(i);keys[iid]=key;table.insert("","end",iid=iid,values=(rec["name"],rec["channel"],"Veri alıyor" if rec["confirmed"] else "Başlatılıyor"))
            for i in selected:
                if table.exists(i):table.selection_add(i)
        def stop():
            for i in table.selection():
                if i in keys:self.stop_record(keys[i])
            refresh()
        btn(f,"Seçili kaydı durdur",stop).pack(side="left",pady=8);btn(f,"Tümünü durdur",lambda:(self.stop_all_records(),refresh())).pack(side="left",pady=8);btn(f,"Yenile",refresh).pack(side="right",pady=8);refresh()
    def record_library(self):
        w=tk.Toplevel(self.root);w.title("Yerel kayıt kitaplığı");w.transient(self.root);w.configure(bg=PANEL);w.geometry("790x500");w.grab_set();icon_window(w)
        f=tk.Frame(w,bg=PANEL,padx=12,pady=12);f.pack(fill="both",expand=True)
        path_label=lbl(f,str(self.record_folder),fg=MUTED,wraplength=740,justify="left");path_label.pack(anchor="w")
        table=ttk.Treeview(f,columns=("name","time","size"),show="headings")
        for k,t,width in (("name","Dosya",340),("time","Son değişiklik",160),("size","Boyut",100)):
            table.heading(k,text=t);table.column(k,width=width)
        table.pack(fill="both",expand=True,pady=10);paths={}
        def refresh():
            table.delete(*table.get_children());paths.clear();path_label.configure(text=str(self.record_folder))
            try:
                for i,(p,ts,size) in enumerate(list_recordings(self.record_folder)):
                    paths[str(i)]=p;table.insert("","end",iid=str(i),values=(p.name,datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S"),f"{size/(1024*1024):.1f} MB"))
            except OSError:self.info("Kayıt klasörü okunamadı.")
        def choose_folder():
            if self.recordings:mb.showinfo("Kayıt klasörü","Önce tüm aktif kayıtları durdurun.",parent=w);return
            folder=fd.askdirectory(parent=w,initialdir=str(self.record_folder.parent))
            if folder:self.record_folder=Path(folder);refresh()
        def open_selected():
            sel=table.selection()
            if not sel:return
            p=paths.get(sel[0])
            if not p:return
            if any(r["path"]==p for r in self.recordings.values()):mb.showinfo("Yerel video","Oynatmadan önce kaydı durdurun.",parent=w);return
            self.stop_local()
            try:self.local_player=self.engine.new(self.local_frame,str(p),local=True);self.file_title.configure(text=p.name);w.destroy()
            except Exception:mb.showwarning("Video",self.engine.error or "Dosya açılamadı.",parent=w)
        table.bind("<Double-1>",lambda e:open_selected());btn(f,"Oynat",open_selected,True).pack(side="left");btn(f,"Kayıt klasörü",choose_folder).pack(side="left");btn(f,"Yenile",refresh).pack(side="right");refresh()
    def ptz_preset(self):
        if self.ptz_busy:self.info("PTZ komutu işleniyor.");return
        cell=self.views[self.view_index]["cells"].get(str(self.selected_slot))
        if not cell:mb.showinfo("PTZ","Önce kamera kutusuna kanal atayın.",parent=self.root);return
        d=self.get_device(cell["id"]);c=cell["channel"]
        if d.get("brand","Dahua")!="Dahua":
            mb.showinfo("PTZ","Bu marka için ONVIF PTZ tur planları ekranını kullanın.",parent=self.root);return
        preset=sd.askinteger("PTZ ön ayarı","Cihazınızda tanımlı ön ayar numarası (1–255):",initialvalue=1,minvalue=1,maxvalue=255,parent=self.root)
        if preset is None:return
        index=sd.askinteger("PTZ kanal tabanı","Üretici API kanal tabanı (0 veya 1; cihaz belgenizi kontrol edin):",initialvalue=0,minvalue=0,maxvalue=1,parent=self.root)
        if index is None:return
        if not mb.askyesno("PTZ",f"{d['name']} / Kanal {c}, ön ayar {preset} konumuna hareket etsin mi?\nHTTPS sertifika doğrulaması açıktır; HTTP yalnızca güvenilir özel ağda kullanılmalıdır.",parent=self.root):return
        snapshot=copy.deepcopy(d);self.ptz_busy=True
        def work():
            try:recall_preset(snapshot,c,preset,index);self.ptz_results.put((snapshot["name"],True))
            except Exception:self.ptz_results.put((snapshot["name"],False))
        threading.Thread(target=work,daemon=True).start();self.info("PTZ ön ayar komutu gönderiliyor.")
    def poll_extensions(self):
        updated=False
        try:
            while True:
                name,ok=self.ptz_results.get_nowait();self.ptz_busy=False
                text="Cihaz PTZ ön ayar komutunu kabul etti." if ok else "PTZ komutu doğrulanmadı. Cihazın CGI desteğini, yetkisini, ağını ve sertifikasını kontrol edin."
                self.log_event("PTZ",name,text);self.info(text);updated=True
        except queue.Empty:pass
        while True:
            try:item=self.probe_results.get_nowait()
            except queue.Empty:break
            if item is None:self.probe_running=False;self.info("Port testi tamamlandı.");continue
            id,host,port,state,ms=item; d=self.get_device(id)
            if not d or d["host"]!=host or d["rtsp_port"]!=port:continue
            before=self.port_info.get(id,("",None))[0];self.port_info[id]=(state,ms);self.status[id]=state;updated=True
            if before!=state:self.log_event("Bağlantı",d["name"],state+(f" ({ms} ms)" if ms is not None else ""))
        now=time.monotonic()
        if now-self.last_record_check>=2:
            self.last_record_check=now
            for key,rec in list(self.recordings.items()):
                try:
                    size=rec["path"].stat().st_size if rec["path"].exists() else 0;state=str(rec["player"].get_state()).split(".")[-1]
                    if size>0 and not rec["confirmed"]:
                        rec["confirmed"]=True; self.log_event("Yerel kayıt",rec["name"],f"Kanal {rec['channel']}: dosyaya veri yazımı başladı.");self.info("Yerel kayıt dosyaya veri yazıyor.");updated=True
                    if state in ("Error","Ended","Stopped") or (not rec["confirmed"] and now-rec["started"]>30):self.stop_record(key,"Kayıt oturumu sona erdi veya veri alınamadı");updated=True
                    elif shutil.disk_usage(rec["path"].parent).free<512*1024**2:self.stop_record(key,"Düşük disk alanı");updated=True
                except OSError:self.stop_record(key,"Kayıt klasörü kullanılamıyor");updated=True
                except Exception:self.stop_record(key,"Kayıt altyapısı hatası");updated=True
        if updated:
            if self.has_tab("devices"):self.refresh_table()
            if self.has_tab("events"):self.update_events()
        if self.events_dirty and now-self.last_event_save>=8:
            try:self.persist()
            except (OSError,ValueError):self.last_event_save=now;self.info("Olay günlüğü kaydedilemedi.")
    def poll(self):
        self.poll_extensions()
        self.nvr_poll()
        self.poll_ports()
        try:
            while True:
                id,status=self.jobs.get_nowait(); self.status[id]=status
                if self.has_tab("devices") and self.table.exists(id):self.table.set(id,"status",status)
        except queue.Empty:pass
        if self.has_tab("live") and self.engine.instance:
            for i,p in list(self.players.items()):
                try:
                    state=str(p.get_state()).split(".")[-1]
                    previous=self.last_states.get(i); self.last_states[i]=state
                    if state=="Error" and previous!=state:
                        cell=self.views[self.view_index]["cells"].get(str(i)); d=self.get_device(cell["id"]) if cell else None
                        if d:self.log_event("Yayın",d["name"],"VLC yayın hatası; bağlantı veya yetkiyi kontrol edin.")
                    self.update_tile(i,{"Playing":"Canlı","Buffering":"Arabellekte","Opening":"Bağlanıyor","Error":"Hata","Ended":"Bitti","Stopped":"Durdu","Paused":"Duraklatıldı"}.get(state,"Bağlanıyor"))
                except Exception:pass
        if self.has_tab("playback") and self.local_player:
            try:
                if not self.seeking:self.time_var.set(max(0,self.local_player.get_position())*1000)
                def fmt(ms):
                    x=max(0,ms)//1000; return f"{x//60:02d}:{x%60:02d}"
                self.time_label.configure(text=f"{fmt(self.local_player.get_time())} / {fmt(self.local_player.get_length())}")
                if self.playback_mode=="archive": self.archive_state.configure(text="Durum: "+str(self.local_player.get_state()).split(".")[-1])
            except Exception:pass
        self.poll_id=self.root.after(600,self.poll)
    def shutdown(self):
        self.root.after_cancel(self.poll_id); self.root.after_cancel(self.animation_id); self.cancel_port_scan(); self.nvr_stop(); self.cancel_tour(); self.stop_monitor(); self.stop_all_records(); self.stop_all(); self.stop_local(); self.engine.close()
        if self.events_dirty:
            try:self.persist()
            except OSError:pass
    def lock(self):
        self.shutdown(); self.vault.password=""; self.vault.data={"devices":[],"views":[]}; clear(self.root); self.root.protocol("WM_DELETE_WINDOW",self.root.destroy); self.root.unbind("<F11>"); self.root.unbind("<Escape>"); self.root.unbind(TAB_CLOSE); Login(self.root,self.vault.path)
    def close(self):
        self.shutdown();self.root.destroy()

def main():
    root=tk.Tk(); Login(root,VAULT); root.mainloop()
if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--self-test":
        from selftest import run
        raise SystemExit(run(sys.argv[2]))
    main()
