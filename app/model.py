"""Zegan Vision data model. No Smart PSS credential decoding."""
from __future__ import annotations
import csv, json, os, re, secrets, tempfile, uuid, ipaddress, base64
from pathlib import Path
from urllib.parse import urlencode, quote
from xml.etree import ElementTree as ET
from dataclasses import dataclass
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from cryptography.exceptions import InvalidTag

MAGIC = b"ZGV1\x00"
AAD = b"ZeganVision:v1"
class VaultError(ValueError): pass

def _key(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode("utf-8"))

def empty_data():
    return {"version": 1, "devices": [], "views": [{"name":"Ana görünüm","size":2,"cells":{}}]}

def encrypt(data, password):
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    return MAGIC+salt+nonce+AESGCM(_key(password,salt)).encrypt(nonce,json.dumps(data,ensure_ascii=False,separators=(",",":")).encode(),AAD)

def decrypt(blob,password):
    if len(blob)<49 or not blob.startswith(MAGIC):
        raise VaultError("Geçerli bir Zegan Vision kasası değil.")
    salt,nonce=blob[5:21],blob[21:33]
    try:
        data=json.loads(AESGCM(_key(password,salt)).decrypt(nonce,blob[33:],AAD))
        if not isinstance(data,dict) or data.get("version")!=1 or not isinstance(data.get("devices"),list) or not isinstance(data.get("views"),list):
            raise VaultError("Kasa biçimi desteklenmiyor.")
        ids=set()
        for device in data["devices"]:
            validate_device(device)
            if not isinstance(device.get("id"),str) or device["id"] in ids: raise VaultError("Yinelenen cihaz kimliği.")
            ids.add(device["id"])
        if not data["views"]: data["views"]=empty_data()["views"]
        for view in data["views"]:
            if not isinstance(view.get("name"),str) or view.get("size") not in (1,2,3,4,5,6,7,8) or not isinstance(view.get("cells"),dict):
                raise VaultError("Görünüm biçimi geçersiz.")
            for slot, cell in view["cells"].items():
                if not str(slot).isdigit() or not isinstance(cell,dict) or cell.get("id") not in ids or not isinstance(cell.get("channel"),int) or cell["channel"]<1 or cell.get("stream") not in (0,1):
                    raise VaultError("Kanal yerleşimi geçersiz.")
        return data
    except (InvalidTag,UnicodeError,json.JSONDecodeError,TypeError,KeyError,AttributeError,ValueError) as exc:
        if isinstance(exc,VaultError): raise
        raise VaultError("Ana parola yanlış veya kasa bozuk.") from None

def write_atomic(path: Path, blob: bytes):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".zgv-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(blob); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

class Vault:
    def __init__(self,path,password,data):
        self.path=Path(path); self.password=password; self.data=data
    @classmethod
    def open(cls,path,password):
        return cls(path,password,decrypt(Path(path).read_bytes(),password))
    @classmethod
    def create(cls,path,password):
        if len(password)<10: raise VaultError("Ana parola en az 10 karakter olmalı.")
        if Path(path).exists(): raise VaultError("Mevcut kasanın üzerine yazılmaz.")
        v=cls(path,password,empty_data()); v.save(); return v
    def save(self):
        write_atomic(self.path,encrypt(self.data,self.password))
    def backup(self,path):
        if Path(path).resolve()==self.path.resolve(): raise VaultError("Yedek için farklı konum seçin.")
        write_atomic(Path(path),encrypt(self.data,self.password))

def blank_device():
    return dict(id=uuid.uuid4().hex,name="",group="Genel",method="IP / DNS",host="",serial="",sdk_port=37777,rtsp_port=554,username="",password="",channels=1,notes="",source="Manuel")
def validate_device(d):
    if not isinstance(d,dict): raise ValueError("Cihaz kaydı geçersiz.")
    for k in ("id","name","group","method","host","serial","username","password","notes","source"):
        if not isinstance(d.get(k),str): raise ValueError(f"{k} alanı geçersiz.")
    if not d["name"].strip(): raise ValueError("Cihaz adı boş bırakılamaz.")
    if d["method"] not in ("IP / DNS","SN / P2P"): raise ValueError("Bağlantı türü geçersiz.")
    if d["method"]=="IP / DNS": clean_host(d["host"])
    elif not d["serial"].strip(): raise ValueError("Seri numarası girin.")
    for k in ("sdk_port","rtsp_port"):
        if not isinstance(d.get(k),int) or not 1<=d[k]<=65535: raise ValueError("Port 1–65535 arasında olmalı.")
    if not isinstance(d.get("channels"),int) or d["channels"]<1: raise ValueError("Kanal sayısı pozitif olmalı.")
    return d

def clean_host(host):
    host=host.strip().strip("[]")
    if not host: raise ValueError("IP veya DNS adresi gerekli.")
    try: return str(ipaddress.ip_address(host))
    except ValueError: pass
    try: host=host.encode("idna").decode()
    except UnicodeError: raise ValueError("Geçersiz IP/DNS.") from None
    if len(host)>253 or not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",part) for part in host.rstrip(".").split(".")):
        raise ValueError("IP/DNS alanına yalnızca adres girin; URL veya port girmeyin.")
    return host

def read_smartpss(path):
    """Only metadata is imported. Encrypted SmartPSS password values are ignored."""
    raw=Path(path).read_bytes()
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper() or b"\x00" in raw:
        raise ValueError("Güvenli olmayan veya desteklenmeyen XML biçimi.")
    root=ET.fromstring(raw)
    if root.tag!="DeviceManager" or root.get("version")!="2.0":
        raise ValueError("DeviceManager 2.0 XML dosyası seçin.")
    result=[]
    for node in root.findall("Device"):
        address=node.get("domain","").strip()
        if not address: continue
        d=blank_device()
        # Examined export uses connect=0 for IP and connect=19 for serial/P2P.
        # For unknown connect values, retain as SN or IP only when address is recognizable.
        connection=node.get("connect","")
        direct=(connection=="0" or (connection!="19" and ("." in address or ":" in address)))
        d.update(name=node.get("name","").strip() or "İsimsiz cihaz",method="IP / DNS" if direct else "SN / P2P",
                 host=address if direct else "",serial="" if direct else address,
                 username=node.get("username",""),source="Smart PSS XML",notes="Kanal sayısını cihazdan doğrulayın; eski parola aktarılmadı.")
        try: d["sdk_port"]=int(node.get("port","37777"))
        except ValueError: d["sdk_port"]=37777
        if not 1<=d["sdk_port"]<=65535: d["sdk_port"]=37777
        validate_device(d); result.append(d)
    return result

def identity(d):
    return (d["method"],(d["serial"] if d["method"]=="SN / P2P" else d["host"]).casefold(),d["sdk_port"],d["username"].casefold())

def merge_devices(existing,incoming):
    keys={identity(d) for d in existing}; added=0
    for d in incoming:
        k=identity(d)
        if k not in keys:
            existing.append(d); keys.add(k); added+=1
    return added, len(incoming)-added

def stream_url(d,channel,stream):
    if d["method"]!="IP / DNS": raise ValueError("SN/P2P kaydı için erişilebilir IP/DNS tanımlayın.")
    if not d["username"] or not d["password"]: raise ValueError("Bilinen cihaz kullanıcı adı ve parolasını girin.")
    if not 1<=channel<=d["channels"]: raise ValueError("Kanal numarası kayıtlı aralık dışında.")
    if stream not in (0,1): raise ValueError("Akış seçimi geçersiz.")
    h=clean_host(d["host"]); h=f"[{h}]" if ":" in h else h
    # In-memory VLC URI only. Never saved, logged or exported.
    return f"rtsp://{quote(d['username'],safe='')}:{quote(d['password'],safe='')}@{h}:{d['rtsp_port']}/cam/realmonitor?"+urlencode({"channel":channel,"subtype":stream})

def export_csv(path,devices):
    def safe(v):
        s=str(v)
        return "'"+s if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")) else s
    with open(path,"w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f,delimiter=";")
        w.writerow(["Cihaz","Marka","Grup","Yöntem","IP / DNS","Seri No","SDK Portu","RTSP Portu","Kullanıcı","Kanal","Parola durumu"])
        for d in devices:
            w.writerow([safe(d["name"]),safe(d.get("brand","Dahua"))]+[safe(d[k]) for k in ("group","method","host","serial","sdk_port","rtsp_port","username","channels")]+["Kayıtlı" if d["password"] else "Gerekli"])
