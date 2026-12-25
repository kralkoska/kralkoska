"""Original Zegan workspace, launcher and animated vector module icons."""
from __future__ import annotations
from platform_support import UI_FONT, IS_MAC, VERSION, TAB_CLOSE
import tkinter as tk
from tkinter import ttk,messagebox as mb
import queue,threading,math
from discovery import list_adapters
from port_scan import COMMON_PORTS,PORT_LABELS,parse_ports,validate_target,scan_ports

BG="#edf2f7"; PANEL="#ffffff"; NAV="#142d46"; TEXT="#17334b"; MUTED="#60778b"; BORDER="#d4e0e9"; ACC="#0078ad"
MODULES={
 "inventory":("Aygıtlar","Kayıtlı cihazlar ve kanallar","#188ac3","devices"),
 "devices":("Aygıt yöneticisi","Ekle, düzenle, içe aktar","#3167be","manage"),
 "live":("Canlı izleme","Kameraları çoklu ekranda izle","#149e83","live"),
 "playback":("Playback","Uzak arşiv ve yerel kayıtlar","#8054c6","playback"),
 "discover":("Ağ tarama","Yerel ağda aygıtları keşfet","#008dba","network"),
 "ports":("Port tarama","TCP bağlantı noktası testi","#c47e20","ports"),
 "nvr":("NVR kayıt","Kayıt planları ve disk yönetimi","#d35b61","nvr"),
 "tours":("PTZ turları","Hareketli kamera tur planları","#0b978c","ptz"),
 "events":("Sağlık ve olaylar","Bağlantı durumları ve olaylar","#d78738","health"),
 "settings":("Ayarlar","Şifreli kasa ve yedekleme","#64788d","settings"),
}
TITLES={"home":"Ana ekran",**{k:v[0] for k,v in MODULES.items()}}

class TabSet:
    def __init__(self): self.keys=["home"];self.active="home"
    def open(self,key):
        if key not in TITLES:raise ValueError("Bilinmeyen modül.")
        created=key not in self.keys
        if created:self.keys.append(key)
        self.active=key
        return created
    def close(self,key):
        if key=="home" or key not in self.keys:return False
        n=self.keys.index(key);self.keys.remove(key)
        if self.active==key:self.active=self.keys[max(0,n-1)]
        return True

class ModuleIcon(tk.Canvas):
    """Colorful animated, original graphical glyph, with no external assets."""
    def __init__(self,parent,kind,color):
        super().__init__(parent,width=72,height=70,bg=PANEL,bd=0,highlightthickness=0)
        self.kind=kind;self.color=color;self.draw(0)
    def draw(self,phase):
        self.delete("all");c=self.color;t=phase%1;wave=(math.sin(t*2*math.pi)+1)/2
        self.create_oval(5,4,67,66,fill=c,outline="")
        # Rounded white glyphs on a high-contrast circular tile.
        def line(*p,**kw): self.create_line(*p,fill="white",width=2.5,capstyle="round",joinstyle="round",**kw)
        def rect(x,y,w,h): self.create_rectangle(x,y,x+w,y+h,outline="white",width=2.5)
        def oval(x,y,r,fill=""):self.create_oval(x-r,y-r,x+r,y+r,outline="white",width=2,fill=fill)
        k=self.kind
        if k=="devices":
            rect(17,21,38,12);rect(17,37,38,12)
            for y in (27,43):oval(24,y,1.7,"white");line(33,y,47,y)
        elif k=="manage":
            rect(19,17,34,35)
            for i,y in enumerate((25,34,43)):
                line(25,y,47,y);oval(30+((i+int(t*3))%3)*6,y,3,c)
        elif k=="live":
            rect(15,18,42,29);line(27,54,45,54);line(36,47,36,54);self.create_polygon(31,25,31,40,43,32,fill="white",outline="")
        elif k=="playback":
            oval(36,34,20);self.create_polygon(31,24,31,44,46,34,fill="white",outline="");self.create_arc(12,10,60,58,start=90,extent=-(45+260*t),style="arc",outline="white",width=2)
        elif k=="network":
            for x,y in ((19,47),(53,47),(36,19)):line(36,34,x,y);oval(x,y,5,c)
            oval(36,34,6,"white");oval(36,34,9+8*wave)
        elif k=="ports":
            rect(16,21,40,28)
            for n in range(4):rect(21+n*9,29,5,10)
            self.create_rectangle(19+int(t*32),25,21+int(t*32),45,fill="white",outline="")
        elif k=="nvr":
            rect(15,21,42,28);oval(26,35,4,"white" if wave>.45 else c);line(36,31,50,31);line(36,39,50,39)
        elif k=="ptz":
            oval(36,33,15);oval(36,33,6,c);self.create_arc(12,9,60,57,start=360*t,extent=92,style="arc",outline="white",width=3);line(36,48,36,55)
        elif k=="health":
            line(16,35,25,35,30,25,36,45,43,28,48,35,56,35);oval(16+40*t,35,2.2,"white")
        else:
            oval(36,34,12);oval(36,34,5,c)
            for i in range(8):
                a=i*math.pi/4+t*math.pi/4;line(36+14*math.cos(a),34+14*math.sin(a),36+21*math.cos(a),34+21*math.sin(a))
        # A small circulating highlight also animates the server, monitor and all other glyphs.
        a=t*math.pi*2; x=36+27*math.cos(a); y=35+27*math.sin(a)
        self.create_oval(x-2,y-2,x+2,y+2,fill="white",outline="")

class WorkspaceUI:
    def init_workspace(self):
        self.tabs=TabSet(); self.tab_frames={};self.home_icons=[];self.animation_id=None;self.animation_phase=0
        self.port_q=queue.Queue();self.port_cancel=None;self.port_running=False;self.port_results=[];self.port_total=0;self.port_target="";self.port_message="Henüz tarama yapılmadı."
        self.playback_mode=None
        self.shell=tk.Frame(self.root,bg=BG);self.shell.pack(fill="both",expand=True)
        top=tk.Frame(self.shell,bg=NAV,height=66);top.pack(fill="x");top.pack_propagate(False)
        brand=tk.Frame(top,bg=PANEL,width=123,height=52);brand.pack(side="left",padx=12,pady=7);brand.pack_propagate(False)
        try:
            from pathlib import Path
            import sys
            base=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))
            self.logo=tk.PhotoImage(file=str(base/"assets"/"zegan_logo.png"));self.brand_img=self.logo.subsample(3,3)
            tk.Label(brand,image=self.brand_img,bg=PANEL,bd=0).pack(expand=True)
        except Exception:tk.Label(brand,text="ZEGAN",bg=PANEL,fg=TEXT,font=(UI_FONT,14,"bold")).pack(expand=True)
        tk.Label(top,text="VISION",font=(UI_FONT,20,"bold"),bg=NAV,fg="white").pack(side="left")
        tk.Label(top,text=f"  {VERSION} | Video yönetim sistemi",font=(UI_FONT,10),bg=NAV,fg="#aec5d6").pack(side="left",padx=5)
        self.wbutton(top,"Kilitle",self.lock,bg="#263f59",fg="white").pack(side="right",padx=13)
        self.wbutton(top,"⌂ Ana ekran",lambda:self.switch("home"),bg="#275574",fg="white").pack(side="right",padx=3)
        self.tabbar=tk.Frame(self.shell,bg="#dce7f0",padx=8,pady=5);self.tabbar.pack(fill="x")
        self.bar=tk.Label(self.shell,text="Hazır",bg="#dce7f0",fg=MUTED,anchor="w",padx=13,pady=6);self.bar.pack(side="bottom",fill="x")
        self.stage=tk.Frame(self.shell,bg=BG);self.stage.pack(fill="both",expand=True,padx=16,pady=12);self.stage.grid_rowconfigure(0,weight=1);self.stage.grid_columnconfigure(0,weight=1)
        self.root.bind(TAB_CLOSE,lambda e:self.close_tab(self.tabs.active))
        self.switch("home");self.animate_icons()
    def wbutton(self,p,s,cmd,bg=PANEL,fg=TEXT,**kw):
        return tk.Button(p,text=s,command=cmd,bg=bg,fg=TEXT if IS_MAC else fg,activebackground="#dcecf6",activeforeground=TEXT,relief="flat",bd=0,padx=10,pady=7,font=(UI_FONT,10,"bold"),cursor="hand2",**kw)
    def has_tab(self,key):return key in self.tab_frames
    def tab_strip(self):
        for w in self.tabbar.winfo_children():w.destroy()
        for i in range(5):self.tabbar.grid_columnconfigure(i,weight=1,uniform="tabs")
        for i,key in enumerate(self.tabs.keys):
            active=key==self.tabs.active;bg=PANEL if active else "#e3edf4";fg=ACC if active else TEXT
            cell=tk.Frame(self.tabbar,bg=bg,highlightbackground=ACC if active else BORDER,highlightthickness=1)
            cell.grid(row=i//5,column=i%5,sticky="ew",padx=2,pady=2)
            if key!="home":tk.Label(cell,text="●",bg=bg,fg=MODULES[key][2],font=(UI_FONT,10)).pack(side="left",padx=(7,0))
            self.wbutton(cell,("⌂ " if key=="home" else "")+TITLES[key],lambda k=key:self.switch(k),bg=bg,fg=fg,anchor="w").pack(side="left",fill="x",expand=True)
            if key!="home":self.wbutton(cell,"×",lambda k=key:self.close_tab(k),bg=bg,fg=MUTED).pack(side="right")
    def animate_icons(self):
        if self.page=="home":
            self.animation_phase=(self.animation_phase+.04)%1
            for icon in self.home_icons:
                if icon.winfo_exists():icon.draw(self.animation_phase)
        self.animation_id=self.root.after(85,self.animate_icons)
    def home_page(self):
        top=tk.Frame(self.content,bg=BG);top.pack(fill="x",pady=(0,14))
        tk.Label(top,text="Ana ekran",font=(UI_FONT,23,"bold"),bg=BG,fg=TEXT).pack(anchor="w")
        tk.Label(top,text="Açmak istediğiniz modülü seçin.",font=(UI_FONT,11),bg=BG,fg=MUTED).pack(anchor="w",pady=(3,0))
        grid=tk.Frame(self.content,bg=BG);grid.pack(fill="both",expand=True)
        for n in range(5):grid.grid_columnconfigure(n,weight=1,uniform="card")
        for n in range(2):grid.grid_rowconfigure(n,weight=1,uniform="card")
        self.home_icons=[]
        for i,(key,(title,desc,color,kind)) in enumerate(MODULES.items()):
            card=tk.Frame(grid,bg=PANEL,highlightbackground=BORDER,highlightthickness=1,padx=8,pady=8)
            card.grid(row=i//5,column=i%5,sticky="nsew",padx=5,pady=5)
            icon=ModuleIcon(card,kind,color);icon.pack(pady=(1,0));self.home_icons.append(icon)
            action=self.wbutton(card,title,lambda k=key:self.switch(k),fg=color);action.pack(fill="x")
            note=tk.Label(card,text=desc,bg=PANEL,fg=MUTED,font=(UI_FONT,9),wraplength=160,justify="center")
            note.pack(pady=(0,3))
            for w in (card,icon,note):w.bind("<Button-1>",lambda e,k=key:self.switch(k))
            card.bind("<Enter>",lambda e,w=card,c=color:w.configure(highlightbackground=c));card.bind("<Leave>",lambda e,w=card:w.configure(highlightbackground=BORDER))
    def inventory_page(self):
        title=tk.Frame(self.content,bg=PANEL,padx=12,pady=12);title.pack(fill="x",pady=(0,10))
        self.inventory_summary=tk.Label(title,text="",bg=PANEL,fg=TEXT,font=(UI_FONT,14,"bold"));self.inventory_summary.pack(side="left")
        self.wbutton(title,"Aygıt yöneticisi",lambda:self.switch("devices"),bg=ACC,fg="white").pack(side="right")
        self.wbutton(title,"Canlı izlemeyi aç",lambda:self.switch("live")).pack(side="right")
        panel=tk.Frame(self.content,bg=PANEL);panel.pack(fill="both",expand=True)
        self.inventory=ttk.Treeview(panel,columns=("brand","kind","address","channels"),show="tree headings")
        self.inventory.heading("#0",text="Grup / Aygıt / Kanal");self.inventory.column("#0",width=320)
        for col,name,width in (("brand","Marka",130),("kind","Tür",125),("address","IP / Seri no",190),("channels","Kanal",70)):
            self.inventory.heading(col,text=name);self.inventory.column(col,width=width)
        s=ttk.Scrollbar(panel,command=self.inventory.yview);self.inventory.configure(yscrollcommand=s.set);s.pack(side="right",fill="y");self.inventory.pack(fill="both",expand=True,padx=8,pady=8)
        self.refresh_inventory()
    def refresh_inventory(self):
        if not self.has_tab("inventory"):return
        self.inventory_summary.configure(text=f"{len(self.devices)} aygıt  •  {sum(d['channels'] for d in self.devices)} kanal")
        self.inventory.delete(*self.inventory.get_children());groups={}
        from advanced import channel_title
        for d in sorted(self.devices,key=lambda x:(x["group"].casefold(),x["name"].casefold())):
            g=d["group"]
            if g not in groups:groups[g]=self.inventory.insert("","end",text=g,open=True)
            ip=d["host"] if d["method"]=="IP / DNS" else d["serial"]
            p=self.inventory.insert(groups[g],"end",text=d["name"],values=(d.get("brand",""),d.get("device_kind",""),ip,d["channels"]))
            for n in range(1,d["channels"]+1):self.inventory.insert(p,"end",text=channel_title(d,n),values=("Kanal","","",n))
    def port_page(self):
        form=tk.Frame(self.content,bg=PANEL,padx=14,pady=14);form.pack(fill="x",pady=(0,10))
        tk.Label(form,text="Tek aygıt · TCP port testi",bg=PANEL,fg=TEXT,font=(UI_FONT,15,"bold")).pack(anchor="w")
        try:self.port_adapters=list_adapters()
        except Exception:self.port_adapters=[]
        self.port_iface=ttk.Combobox(form,state="readonly",values=[f"{a['name']} • {a['ip']} • {a['network']}" for a in self.port_adapters]);self.port_iface.pack(fill="x",pady=8)
        if self.port_adapters:self.port_iface.current(0)
        line=tk.Frame(form,bg=PANEL);line.pack(fill="x")
        self.port_host=tk.StringVar(value=self.port_target);self.port_spec=tk.StringVar(value=",".join(map(str,COMMON_PORTS)))
        tk.Label(line,text="Hedef IPv4",bg=PANEL,fg=TEXT).pack(side="left");ttk.Entry(line,textvariable=self.port_host,width=19).pack(side="left",padx=8)
        tk.Label(line,text="TCP portları",bg=PANEL,fg=TEXT).pack(side="left");ttk.Entry(line,textvariable=self.port_spec).pack(side="left",fill="x",expand=True,padx=8)
        self.wbutton(line,"Tara",self.start_port_scan,bg=ACC,fg="white").pack(side="left");self.wbutton(line,"Durdur",self.cancel_port_scan).pack(side="left")
        tk.Label(form,text="Yalnızca yetkili, doğrudan bağlı özel IPv4 ağındaki tek aygıt. En fazla 256 port; açık port cihaz türünü veya kimlik doğrulamayı kanıtlamaz.",bg=PANEL,fg=MUTED,wraplength=900,justify="left").pack(anchor="w",pady=(8,0))
        self.port_status=tk.Label(form,text=self.port_message,bg=PANEL,fg=ACC,anchor="w");self.port_status.pack(fill="x",pady=(8,0))
        panel=tk.Frame(self.content,bg=PANEL);panel.pack(fill="both",expand=True)
        from nvr_ui import table
        self.port_table=table(panel,[("port","TCP portu",110),("hint","Yaygın servis / varsayılan",240),("status","Sonuç",160),("ms","Süre (ms)",100)])
        self.refresh_ports()
    def refresh_ports(self):
        if not self.has_tab("ports"):return
        self.port_table.delete(*self.port_table.get_children())
        for p,state,ms in sorted(self.port_results):self.port_table.insert("","end",values=(p,PORT_LABELS.get(p,"—"),state,ms))
        self.port_status.configure(text=self.port_message)
    def start_port_scan(self):
        if self.port_running:self.info("Port taraması zaten çalışıyor.");return
        try:
            i=self.port_iface.current()
            if i<0:raise ValueError("Etkin yerel bağdaştırıcı seçin.")
            a=self.port_adapters[i];target=validate_target(a["ip"],a["network"],self.port_host.get());ports=parse_ports(self.port_spec.get())
        except ValueError as exc:mb.showwarning("Port tarama",str(exc),parent=self.root);return
        if not mb.askyesno("Yetkili bağlantı testi",f"{target} adresindeki {len(ports)} TCP portu test edilsin mi? Yalnızca yetkiniz olan aygıtı tarayın.",parent=self.root):return
        self.port_running=True;self.port_target=target;self.port_total=len(ports);self.port_results=[];self.port_cancel=threading.Event();token=self.port_cancel;self.port_message=f"{target} · Tarama başladı (0/{len(ports)})";self.refresh_ports()
        def worker():
            try:scan_ports(a["ip"],a["network"],target,ports,token,lambda row:self.port_q.put(("result",row)));self.port_q.put(("done",token.is_set()))
            except Exception:self.port_q.put(("error",None))
        threading.Thread(target=worker,daemon=True).start()
    def cancel_port_scan(self):
        if self.port_cancel:self.port_cancel.set()
    def poll_ports(self):
        changed=False
        while True:
            try:kind,val=self.port_q.get_nowait()
            except queue.Empty:break
            changed=True
            if kind=="result":
                self.port_results.append(val);self.port_message=f"{self.port_target} · {len(self.port_results)}/{self.port_total} test"
            else:
                self.port_running=False
                self.port_message=f"{self.port_target} · "+("Tarama başarısız." if kind=="error" else "Durduruldu." if val else "Tamamlandı.")+f" {len(self.port_results)} sonuç · {sum(r[1]=='Açık' for r in self.port_results)} açık"
                self.info(self.port_message)
        if changed:self.refresh_ports()
