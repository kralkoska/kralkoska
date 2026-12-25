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
