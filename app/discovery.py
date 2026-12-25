"""Explicit local IPv4 discovery: WS-Discovery + optional bounded LAN reachability inventory."""
from __future__ import annotations
import ipaddress, socket, time, uuid, re, subprocess, sys, threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, unquote
from xml.etree import ElementTree as ET

LOCAL=(ipaddress.ip_network("10.0.0.0/8"),ipaddress.ip_network("172.16.0.0/12"),ipaddress.ip_network("192.168.0.0/16"),ipaddress.ip_network("169.254.0.0/16"))
GROUP=("239.255.255.250",3702)
def local_network(net):
    n=ipaddress.ip_network(net,strict=False)
    if n.version!=4 or not any(n.subnet_of(l) for l in LOCAL):raise ValueError("Yalnızca özel IPv4 yerel ağları seçilebilir.")
    return n
def list_adapters():
    import psutil
    rows=[]
    stats=psutil.net_if_stats()
    for name,addresses in psutil.net_if_addrs().items():
        if name in stats and not stats[name].isup:continue
        for a in addresses:
            if a.family!=socket.AF_INET or not a.netmask:continue
            try:
                ip=ipaddress.ip_address(a.address);net=local_network(f"{a.address}/{a.netmask}")
                if ip not in net:continue
                rows.append({"name":name,"ip":str(ip),"network":str(net)})
            except ValueError:pass
    return rows
def validate_scope(interface,scope,active=False,adapters=None):
    rows=list_adapters() if adapters is None else adapters
    iface=next((a for a in rows if a["ip"]==interface),None)
    if not iface:raise ValueError("Etkin yerel ağ bağdaştırıcısı seçilmeli.")
    net=local_network(scope);connected=local_network(iface["network"])
    if not net.subnet_of(connected):raise ValueError("Tarama aralığı seçili bağdaştırıcının doğrudan bağlı ağı içinde olmalı.")
    if active and net.num_addresses>256:raise ValueError("Etkin erişim testi bir işlemde en fazla /24 ağ ile sınırlandırılır. Daha küçük yerel dilimler seçin.")
    return net
def _safe_xml(raw):
    if len(raw)>1024*1024 or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper() or b"\x00" in raw:
        raise ValueError("Geçersiz XML.")
    return ET.fromstring(raw)
def _lname(tag):return tag.rsplit("}",1)[-1]
def _texts(node,tag):return " ".join((e.text or "").strip() for e in node.iter() if _lname(e.tag)==tag)
def classify(types,scopes):
    t={x.split(":")[-1].lower() for x in types.split()}
    scopes=[unquote(x).lower() for x in scopes.split()]
    onvif=[s for s in scopes if s.startswith("onvif://www.onvif.org/")]
    if not onvif and not t.intersection({"networkvideotransmitter","networkvideostorage","networkvideorecorder"}):
        return "Diğer / WSD"
    if t.intersection({"networkvideostorage","networkvideorecorder"}) or any(s.split("/type/")[-1] in ("network_video_storage","video_recorder","networkvideostorage","nvr","dvr") for s in onvif if "/type/" in s):
        return "Kayıt cihazı"
    # NVT service can be a multi-channel recorder as well; treat conservatively as video device.
    if "networkvideotransmitter" in t or any(s.split("/type/")[-1] in ("video_encoder","network_video_transmitter","networkvideotransmitter","ptz","video_camera") for s in onvif if "/type/" in s):
        return "Kamera / video aygıtı"
    return "ONVIF belirsiz"
def vendor_hint(text):
    low=unquote(text).casefold()
    if "hikvision" in low or "hikvision" in low.replace(" ",""):return "Hikvision"
    if "dahua" in low:return "Dahua"
    if "uniview" in low or re.search(r"\bunv\b",low) or "/unv" in low:return "Uniview"
    return "Bilinmiyor"
def parse_probe(raw,source,network):
    try:
        net=local_network(network);ip=ipaddress.ip_address(source)
        if ip not in net:return []
        root=_safe_xml(raw)
    except (ValueError,ET.ParseError):return []
    results=[]
    for match in root.iter():
        if _lname(match.tag)!="ProbeMatch":continue
        types=_texts(match,"Types");scopes=_texts(match,"Scopes");xaddrs=_texts(match,"XAddrs").split()
        kind=classify(types,scopes);manufacturer=vendor_hint(scopes)
        # Discovery packets are unauthenticated. Never follow URLs on another host.
        endpoint=""
        for addr in xaddrs:
            try:
                p=urlsplit(addr)
                if p.scheme in ("http","https") and p.hostname==source and not p.username and not p.password and not p.fragment and (p.port is None or 1<=p.port<=65535):
                    endpoint=addr;break
            except ValueError:pass
        names=[unquote(s.rsplit("/",1)[-1]) for s in scopes.split() if "/name/" in s.lower()]
        label=(names[0][:100] if names else source)
        results.append({"ip":source,"name":label,"kind":kind,"brand":manufacturer,"endpoint":endpoint,"source":"WS-Discovery","eligible":kind in ("Kayıt cihazı","Kamera / video aygıtı") and bool(endpoint)})
    return results
def _probe_message():
    # Untyped WS-Discovery probe also finds non-ONVIF WSD devices; filter before add.
    return (f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"><s:Header><a:MessageID>urn:uuid:{uuid.uuid4()}</a:MessageID><a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To><a:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</a:Action></s:Header><s:Body><d:Probe/></s:Body></s:Envelope>').encode()
def ws_discover(interface,scope,cancel=None,seconds=4):
    net=validate_scope(interface,scope)
    found={}
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_UDP) as sock:
        sock.bind((interface,0));sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(interface))
        sock.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,1);sock.settimeout(.35)
        sock.sendto(_probe_message(),GROUP);sock.sendto(_probe_message(),GROUP)
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline and not(cancel and cancel.is_set()):
            try:raw,peer=sock.recvfrom(65535)
            except socket.timeout:continue
            for row in parse_probe(raw,peer[0],str(net)):
                prior=found.get(row["ip"])
                if not prior or row["eligible"] or not prior["eligible"]:found[row["ip"]]=row
    return list(found.values())
def _ping(ip):
    try:
        if sys.platform=="win32":
            cmd=["ping","-n","1","-w","350",ip]; flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
        elif sys.platform=="darwin":cmd=["/sbin/ping","-c","1","-W","350",ip];flags=0
        else:cmd=["ping","-c","1","-W","1",ip];flags=0
        return subprocess.run(cmd,capture_output=True,timeout=2,creationflags=flags).returncode==0
    except (OSError,subprocess.TimeoutExpired):return False
def neighbors(interface,scope,active=False,cancel=None):
    net=validate_scope(interface,scope,active)
    rows=set()
    if active:
        hosts=[str(ip) for ip in net.hosts() if str(ip)!=interface]
        def one(ip):
            return ip if not(cancel and cancel.is_set()) and _ping(ip) else None
        with ThreadPoolExecutor(max_workers=16) as pool:
            rows.update(x for x in pool.map(one,hosts) if x)
    # Include OS-neighbor cache; cache presence does not establish online status.
    try:
        cmd=["arp","-a"] if sys.platform=="win32" else (["/usr/sbin/arp","-an"] if sys.platform=="darwin" else ["ip","neigh"])
        raw=subprocess.run(cmd,capture_output=True,text=True,errors="replace",timeout=3,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0) if sys.platform=="win32" else 0).stdout
        for s in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b",raw):
            try:
                a=ipaddress.ip_address(s)
                if a in net and str(a)!=interface and a!=net.broadcast_address and a!=net.network_address:rows.add(str(a))
            except ValueError:pass
    except (OSError,subprocess.TimeoutExpired):pass
    return [{"ip":s,"name":s,"kind":"Belirsiz / diğer ağ aygıtı","brand":"Bilinmiyor","endpoint":"","source":"ICMP / komşu önbelleği" if active else "Komşu önbelleği","eligible":False} for s in sorted(rows,key=ipaddress.ip_address)]
def scan(interface,scope,active=False,cancel=None):
    validate_scope(interface,scope,active)
    # Discovery can fail on a firewall; show the error rather than imply full coverage.
    found=ws_discover(interface,scope,cancel)
    devices={d["ip"]:d for d in neighbors(interface,scope,active,cancel)}
    for d in found:devices[d["ip"]]=d
    return sorted(devices.values(),key=lambda d:ipaddress.ip_address(d["ip"]))
