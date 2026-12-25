"""Version 1.1 model helpers. All connections use operator-entered credentials."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
import re, socket, time, uuid
from model import clean_host, stream_url

PORT_STATES=("Port açık","Ulaşılamadı")
ARCHIVE_MODES=("Dahua eski / cam/playback","Dahua yeni / rtsp/playback")
EVENT_LIMIT=2000
BRANDS=("Dahua","Hikvision","Uniview","Genel RTSP")
DEVICE_KINDS=("Kamera","NVR / DVR")
DEFAULTS={"brand":"Dahua","device_kind":"NVR / DVR","onvif_scheme":"https","onvif_port":443,"onvif_path":"/onvif/device_service","favorite_channels":[],"channel_names":{},"model":"","web_scheme":"https","web_port":443,"archive_mode":ARCHIVE_MODES[0],"live_path":""}

def upgrade_data(data):
    """Extend v1.0 data without changing its encryption format or stored credentials."""
    for d in data["devices"]:
        for k,v in DEFAULTS.items():
            if k not in d: d[k]=v.copy() if isinstance(v,(dict,list)) else v
        validate_extension(d)
    data.setdefault("events",[])
    if not isinstance(data["events"],list): raise ValueError("Olay günlüğü geçersiz.")
    for event in data["events"]:
        if not isinstance(event,dict) or not all(isinstance(event.get(k),str) for k in ("time","type","device","detail")):
            raise ValueError("Olay kaydı geçersiz.")
    data["events"]=data["events"][-EVENT_LIMIT:]
    from nvr_core import normalize_config
    normalize_config(data)
    data["schema_revision"]=3
    return data

def validate_extension(d):
    if d.get("brand") not in BRANDS or d.get("device_kind") not in DEVICE_KINDS:raise ValueError("Marka veya aygıt türü geçersiz.")
    if d.get("onvif_scheme") not in ("http","https") or type(d.get("onvif_port")) is not int or not 1<=d["onvif_port"]<=65535:raise ValueError("ONVIF portu geçersiz.")
    path=d.get("onvif_path")
    if not isinstance(path,str) or not path.startswith("/") or path.startswith("//") or any(c in path for c in ("\n","\r","\x00","@","#","\\"," ")):raise ValueError("ONVIF servis yolu geçersiz.")
    if not isinstance(d.get("favorite_channels"),list) or not all(type(c) is int and c>=1 for c in d["favorite_channels"]): raise ValueError("Favori kanal listesi geçersiz.")
    if not isinstance(d.get("channel_names"),dict) or not all(str(k).isdigit() and int(k)>0 and isinstance(v,str) for k,v in d["channel_names"].items()): raise ValueError("Kanal adları geçersiz.")
    if not isinstance(d.get("model"),str): raise ValueError("Model geçersiz.")
    if d.get("web_scheme") not in ("http","https") or type(d.get("web_port")) is not int or not 1<=d["web_port"]<=65535: raise ValueError("Web portu geçersiz.")
    if d.get("archive_mode") not in ARCHIVE_MODES: raise ValueError("Arşiv bağlantı türü geçersiz.")
    validate_live_path(d.get("live_path",""))
    d["favorite_channels"]=sorted({c for c in d["favorite_channels"] if c<=d["channels"]})

def validate_live_path(path):
    if not isinstance(path,str):raise ValueError("RTSP yolu geçersiz.")
    if not path: return
    # Only a relative path on the explicitly saved camera, never a second host or credentials.
    if not path.startswith("/") or path.startswith("//") or any(c in path for c in ("\r","\n","\x00","#","\\","@"," ")):
        raise ValueError("RTSP yolu / ile başlamalı, sunucu/kimlik bilgisi içermemelidir.")
    if "://" in path or re.search(r"\{(?!channel\}|subtype\})",path): raise ValueError("Yalnızca {channel} ve {subtype} alanları kullanılabilir.")
    if "{" in path.replace("{channel}","").replace("{subtype}","") or "}" in path.replace("{channel}","").replace("{subtype}",""): raise ValueError("Geçersiz RTSP alanı.")

def _rtsp_base(d,channel,stream):
    return stream_url(d,channel,stream).split("/cam/realmonitor?",1)[0]
def rtsp_url(d,channel,stream):
    base=_rtsp_base(d,channel,stream)
    path=d.get("live_path","")
    if path:
        validate_live_path(path)
        return base+path.replace("{channel}",str(channel)).replace("{subtype}",str(stream))
    brand=d.get("brand","Dahua")
    if brand=="Dahua":return stream_url(d,channel,stream)
    if brand=="Hikvision":return base+f"/Streaming/Channels/{channel*100+1+stream}"
    if brand=="Uniview":
        if d.get("device_kind","NVR / DVR")=="Kamera":
            if channel!=1:raise ValueError("Uniview tek kamera: özel RTSP yolu ile ek lens/kanal tanımlayın.")
            return base+f"/media/video{stream+1}"
        return base+f"/unicast/c{channel}/s{stream}/live"
    raise ValueError("Genel RTSP kaydı için gelişmiş ayarlarda özel yayın yolu girin.")

def channel_title(d,channel):
    return d.get("channel_names",{}).get(str(channel)) or f"Kanal {channel}"

def archive_url(d,channel,start,end,basis="Cihaz yerel saati",stream=0):
    base=stream_url(d,channel,stream).split("/cam/realmonitor?",1)[0]
    fmt="%Y-%m-%d %H:%M:%S"
    try: a=datetime.strptime(start,fmt); b=datetime.strptime(end,fmt)
    except ValueError:raise ValueError("Tarih biçimi YYYY-AA-GG SS:DD:SS olmalı.") from None
    if b<=a or b-a>timedelta(hours=24):raise ValueError("Bitiş başlangıçtan sonra olmalı; sorgu en fazla 24 saat olabilir.")
    if basis not in ("Cihaz yerel saati","UTC"):raise ValueError("Saat türü geçersiz.")
    brand=d.get("brand","Dahua")
    if brand in ("Hikvision","Uniview"):
        # User-selected UTC or PC-local time converted to UTC. PC timezone must match device for local entries.
        def utc(dt):return dt.replace(tzinfo=timezone.utc) if basis=="UTC" else dt.astimezone(timezone.utc)
        a,b=utc(a),utc(b)
        if brand=="Hikvision":
            return base+f"/Streaming/tracks/{channel*100+1+stream}?"+urlencode({"starttime":a.strftime("%Y%m%dt%H%M%Sz"),"endtime":b.strftime("%Y%m%dt%H%M%Sz")})
        if d.get("device_kind")!="NVR / DVR":raise ValueError("Uniview IPC uzak arşiv bu profilde desteklenmiyor.")
        return base+f"/c{channel}/b{int(a.timestamp())}/e{int(b.timestamp())}/replay/"
    if brand!="Dahua":raise ValueError("Bu marka için uzak arşiv yolu yok.")
    mode=d.get("archive_mode",ARCHIVE_MODES[0])
    if mode==ARCHIVE_MODES[0]:
        params={"channel":channel,"starttime":a.strftime("%Y_%m_%d_%H_%M_%S"),"endtime":b.strftime("%Y_%m_%d_%H_%M_%S")}
        return base+"/cam/playback?"+urlencode(params)
    if mode==ARCHIVE_MODES[1]:
        params={"channel":channel,"subtype":stream,"starttime":a.strftime("%Y-%m-%dT%H:%M:%SZ"),"endtime":b.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if basis=="Cihaz yerel saati":params["localtime"]="true"
        return base+"/rtsp/playback?"+urlencode(params)
    raise ValueError("Arşiv türü desteklenmiyor.")

def web_url(d):
    if d["method"]!="IP / DNS":raise ValueError("Cihaz web arayüzü için IP / DNS kaydı gereklidir.")
    h=clean_host(d["host"]); h=f"[{h}]" if ":" in h else h
    scheme=d.get("web_scheme","https"); port=d.get("web_port",443)
    if scheme not in ("http","https") or type(port) is not int or not 1<=port<=65535:raise ValueError("Web adresi geçersiz.")
    return f"{scheme}://{h}:{port}/"

def probe_port(host,port,timeout=2.5):
    """TCP reachability only, no authentication or discovery."""
    t=time.monotonic()
    try:
        with socket.create_connection((host,port),timeout=timeout):pass
        return "Port açık",round((time.monotonic()-t)*1000)
    except OSError:return "Ulaşılamadı",None

def add_event(data,kind,device,detail):
    events=data.setdefault("events",[])
    events.append({"time":datetime.now().isoformat(sep=" ",timespec="seconds"),"type":str(kind),"device":str(device),"detail":str(detail)})
    del events[:-EVENT_LIMIT]

def safe_record_path(folder,channel):
    folder=Path(folder).resolve()
    # VLC stream-out syntax interprets delimiters; never pass an unsafe path to it.
    if any(c in str(folder) for c in ("'","\"","{","}",",","\n","\r","=","#",";","|")):raise ValueError("Kayıt klasörünün yolu VLC için uygun değil.")
    folder.mkdir(parents=True,exist_ok=True)
    name=datetime.now().strftime("Zegan_%Y%m%d_%H%M%S")+f"_K{channel}_{uuid.uuid4().hex[:8]}.ts"
    return folder/name

def list_recordings(folder):
    folder=Path(folder).resolve()
    if not folder.exists():return []
    result=[]
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in (".ts",".mp4",".mkv",".avi",".dav",".mov"):
            try:st=p.stat();result.append((p,st.st_mtime,st.st_size))
            except OSError:pass
    return sorted(result,key=lambda x:x[1],reverse=True)

def ptz_preset_url(d,channel,preset,index_base=0):
    """Dahua documented CGI preset recall; device must support it."""
    if type(channel) is not int or not 1<=channel<=d["channels"]:raise ValueError("Kanal numarası geçersiz.")
    if type(preset) is not int or not 1<=preset<=255:raise ValueError("Ön ayar numarası 1–255 arasında olmalı.")
    if index_base not in (0,1):raise ValueError("PTZ kanal tabanı geçersiz.")
    return web_url(d)+"cgi-bin/ptz.cgi?"+urlencode({"action":"start","channel":channel-1+index_base,"code":"GotoPreset","arg1":0,"arg2":preset,"arg3":0})

def recall_preset(d,channel,preset,index_base=0):
    """Only explicit, authorized preset recalls; no password guessing, redirect, proxy or TLS bypass."""
    from urllib.request import build_opener, HTTPDigestAuthHandler, HTTPPasswordMgrWithDefaultRealm, ProxyHandler, HTTPRedirectHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    if not d["username"] or not d["password"]:raise ValueError("Yetkili cihaz kullanıcı adı ve parolası gerekli.")
    base=web_url(d); url=ptz_preset_url(d,channel,preset,index_base)
    mgr=HTTPPasswordMgrWithDefaultRealm();mgr.add_password(None,base,d["username"],d["password"])
    op=build_opener(ProxyHandler({}),NoRedirect(),HTTPDigestAuthHandler(mgr))
    with op.open(url,timeout=5) as resp:
        if resp.status!=200 or resp.read(256).strip()!=b"OK":raise RuntimeError("Cihaz PTZ komutunu doğrulamadı.")
    return True
