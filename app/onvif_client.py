"""Minimal ONVIF SOAP client for authorized device information, media and PTZ presets."""
from __future__ import annotations
import base64,hashlib,secrets,uuid
from datetime import datetime,timezone
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPDigestAuthHandler,HTTPPasswordMgrWithDefaultRealm,ProxyHandler,HTTPRedirectHandler
from xml.etree import ElementTree as ET
from model import clean_host
from discovery import _safe_xml,_lname

SOAP="http://www.w3.org/2003/05/soap-envelope"
WSA="http://www.w3.org/2005/08/addressing"
WSSE="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
PWD_TYPE="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest"
NONCE_TYPE="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary"
DEVICE="http://www.onvif.org/ver10/device/wsdl"
MEDIA="http://www.onvif.org/ver10/media/wsdl"
PTZ="http://www.onvif.org/ver20/ptz/wsdl"

def origin(url):
    p=urlsplit(url)
    if p.scheme not in ("http","https") or not p.hostname or p.username is not None or p.password is not None or p.fragment:raise ValueError("ONVIF servis adresi geçersiz.")
    return (p.scheme,p.hostname.casefold(),p.port or (443 if p.scheme=="https" else 80))
def device_endpoint(d):
    if d["method"]!="IP / DNS":raise ValueError("ONVIF için IP/DNS bağlantısı gerekir.")
    host=clean_host(d["host"]);host=f"[{host}]" if ":" in host else host
    scheme=d.get("onvif_scheme","https");port=d.get("onvif_port",443);path=d.get("onvif_path","/onvif/device_service")
    if scheme not in ("http","https") or type(port) is not int or not 1<=port<=65535 or not isinstance(path,str) or not path.startswith("/") or path.startswith("//") or any(c in path for c in ("\r","\n","\x00","#","@","\\"," ")):raise ValueError("ONVIF adresi geçersiz.")
    url=f"{scheme}://{host}:{port}{path}";origin(url);return url
def _e(parent,ns,tag,text=None,attrib=None):
    x=ET.SubElement(parent,ET.QName(ns,tag),attrib or {})
    if text is not None:x.text=str(text)
    return x
def make_envelope(url,namespace,command,username,password,params=None,nonce=None,created=None):
    if not username or not password:raise ValueError("Bilinen yetkili ONVIF kimlik bilgileri gerekli.")
    nonce=nonce or secrets.token_bytes(20)
    created=created or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest=base64.b64encode(hashlib.sha1(nonce+created.encode("utf-8")+password.encode("utf-8")).digest()).decode()
    env=ET.Element(ET.QName(SOAP,"Envelope"));header=_e(env,SOAP,"Header")
    _e(header,WSA,"Action",namespace+"/"+command);_e(header,WSA,"MessageID","urn:uuid:"+str(uuid.uuid4()));_e(header,WSA,"To",url)
    sec=_e(header,WSSE,"Security");token=_e(sec,WSSE,"UsernameToken")
    _e(token,WSSE,"Username",username);_e(token,WSSE,"Password",digest,{"Type":PWD_TYPE});_e(token,WSSE,"Nonce",base64.b64encode(nonce).decode(),{"EncodingType":NONCE_TYPE});_e(token,WSU,"Created",created)
    body=_e(env,SOAP,"Body");op=_e(body,namespace,command)
    for k,v in (params or {}).items():_e(op,namespace,k,v)
    return ET.tostring(env,encoding="utf-8",xml_declaration=True)
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
class Client:
    def __init__(self,d,timeout=5):
        self.d=d; self.base=device_endpoint(d);self.origin=origin(self.base);self.timeout=timeout
        if not d["username"] or not d["password"]:raise ValueError("Yetkili ONVIF kullanıcı adı/parolası girin.")
        mgr=HTTPPasswordMgrWithDefaultRealm();mgr.add_password(None,self.base.rsplit("/",1)[0]+"/",d["username"],d["password"]);mgr.add_password(None,f"{self.origin[0]}://{urlsplit(self.base).netloc}/",d["username"],d["password"])
        self.opener=build_opener(ProxyHandler({}),NoRedirect(),HTTPDigestAuthHandler(mgr))
        self.services={}
    def call(self,url,ns,cmd,params=None):
        if origin(url)!=self.origin:raise ValueError("Cihaz başka sunucu/port/protokol bildirdi; kimlik bilgisi gönderilmedi.")
        raw=make_envelope(url,ns,cmd,self.d["username"],self.d["password"],params)
        req=Request(url,data=raw,headers={"Content-Type":f'application/soap+xml; charset=utf-8; action="{ns}/{cmd}"',"Accept":"application/soap+xml"},method="POST")
        with self.opener.open(req,timeout=self.timeout) as r:
            if r.status!=200:raise RuntimeError("ONVIF cihazı isteği kabul etmedi.")
            root=_safe_xml(r.read(1024*1024+1))
        if any(_lname(x.tag)=="Fault" for x in root.iter()):raise RuntimeError("ONVIF servis hatası.")
        if not any(_lname(x.tag)==cmd+"Response" for x in root.iter()):raise RuntimeError("Beklenen ONVIF yanıtı alınamadı.")
        return root
    def info(self):
        r=self.call(self.base,DEVICE,"GetDeviceInformation")
        keys={"Manufacturer","Model","FirmwareVersion","SerialNumber","HardwareId"}
        return {_lname(x.tag):x.text or "" for x in r.iter() if _lname(x.tag) in keys}
    def get_services(self):
        if self.services:return self.services
        root=self.call(self.base,DEVICE,"GetServices",{"IncludeCapability":"false"})
        for service in root.iter():
            if _lname(service.tag)!="Service":continue
            ns=next((x.text for x in service if _lname(x.tag)=="Namespace"),None)
            addr=next((x.text for x in service if _lname(x.tag)=="XAddr"),None)
            if ns and addr:
                try:
                    if origin(addr)==self.origin:self.services[ns]=addr
                except ValueError:pass
        return self.services
    def profiles(self):
        address=self.get_services().get(MEDIA)
        if not address:raise RuntimeError("ONVIF Media1 servisi bulunamadı veya başka adreste.")
        r=self.call(address,MEDIA,"GetProfiles"); profiles=[]
        for p in r.iter():
            if _lname(p.tag)!="Profiles" or not p.get("token"):continue
            name=next((x.text for x in p if _lname(x.tag)=="Name"),"Profil")
            profiles.append({"token":p.get("token"),"name":name,"ptz":any(_lname(x.tag)=="PTZConfiguration" for x in p)})
        return profiles
    def presets(self,profile_token):
        address=self.get_services().get(PTZ)
        if not address:raise RuntimeError("ONVIF PTZ servisi bulunamadı.")
        if profile_token not in {p["token"] for p in self.profiles() if p["ptz"]}:raise ValueError("PTZ profili bulunamadı.")
        root=self.call(address,PTZ,"GetPresets",{"ProfileToken":profile_token});result=[]
        for e in root.iter():
            if _lname(e.tag)=="Preset" and e.get("token"):
                result.append({"token":e.get("token"),"name":next((x.text for x in e if _lname(x.tag)=="Name"),e.get("token"))})
        return result
    def goto(self,profile_token,preset_token):
        address=self.get_services().get(PTZ)
        if not address:raise RuntimeError("ONVIF PTZ servisi bulunamadı.")
        # Restrict moves to the explicitly loaded profile and device-defined preset.
        if preset_token not in {p["token"] for p in self.presets(profile_token)}:raise ValueError("Cihazda bu ön ayar bulunamadı.")
        self.call(address,PTZ,"GotoPreset",{"ProfileToken":profile_token,"PresetToken":preset_token})
        return True
