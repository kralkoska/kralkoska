"""Bounded TCP reachability diagnostics for one directly connected, authorized IPv4 host."""
from __future__ import annotations
import ipaddress
import socket
import errno
import time
from concurrent.futures import ThreadPoolExecutor
from discovery import validate_scope

COMMON_PORTS = (80, 443, 554, 8000, 8080, 8443, 37777)
PORT_LABELS = {80:"HTTP / web",443:"HTTPS / web",554:"RTSP",8000:"Hikvision SDK (varsayılan)",8080:"Alternatif web",8443:"Alternatif HTTPS",37777:"Dahua SDK (varsayılan)",8554:"Alternatif RTSP"}
MAX_PORTS = 256

def parse_ports(text):
    ports=set()
    if len(text)>2048: raise ValueError("Port listesi çok uzun.")
    for item in text.split(","):
        parts=item.strip().split("-")
        if len(parts) not in (1,2) or any(not x.strip().isascii() or not x.strip().isdigit() for x in parts):
            raise ValueError("Port biçimi: 80,443,554,8000-8010")
        a=int(parts[0]); b=int(parts[-1])
        if not 1<=a<=b<=65535 or b-a+1>MAX_PORTS:
            raise ValueError("1–65535 aralığında, işlem başına en fazla 256 TCP portu.")
        ports.update(range(a,b+1))
        if len(ports)>MAX_PORTS: raise ValueError("İşlem başına en fazla 256 TCP portu.")
    return sorted(ports)

def validate_target(interface,scope,host,adapters=None):
    net=validate_scope(interface,scope,adapters=adapters)
    try: ip=ipaddress.IPv4Address(host.strip())
    except ValueError: raise ValueError("Tek bir yerel IPv4 adresi girin; DNS ve aralık desteklenmez.")
    if ip not in net or ip.is_multicast or ip.is_unspecified or ip.is_loopback or (net.prefixlen<31 and ip in (net.network_address,net.broadcast_address)) or str(ip)==interface:
        raise ValueError("Hedef seçili doğrudan bağlı yerel ağda başka bir aygıt olmalıdır.")
    return str(ip)

def check_port(interface,host,port,timeout=.85):
    start=time.monotonic()
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.bind((interface,0))
            code=sock.connect_ex((host,port))
        state="Açık" if code==0 else ("Kapalı (reddedildi)" if code in (errno.ECONNREFUSED,10061) else "Yanıt yok / filtreli")
    except (socket.timeout,TimeoutError): state="Yanıt yok / filtreli"
    except OSError: state="Bağlantı hatası"
    return port,state,round((time.monotonic()-start)*1000)

def scan_ports(interface,scope,host,ports,cancel,on_result,adapters=None,checker=check_port):
    target=validate_target(interface,scope,host,adapters)
    ports=sorted(set(ports))
    if not ports or len(ports)>MAX_PORTS or any(type(p) is not int or not 1<=p<=65535 for p in ports):
        raise ValueError("Geçersiz port listesi.")
    def run(p):
        if cancel.is_set(): return
        row=checker(interface,target,p)
        if not cancel.is_set(): on_result(row)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(run,ports))
