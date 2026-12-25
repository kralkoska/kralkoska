"""VLC integration, using official installed VLC runtime via python-vlc."""
import sys
from runtime_layout import configure_vlc
from pathlib import Path

class Engine:
    def __init__(self):
        self.instance=None; self.error=None; self.version=None; self.previews=[]; self.active_container=None
        self.backend="macOS Tk / VLC bellek önizleme" if sys.platform=="darwin" else ("Windows HWND / VLC" if sys.platform=="win32" else "X11 / VLC")
        self.detail=""
        self.runtime_handles=[]
        try:
            self.runtime_handles=configure_vlc()
            import vlc
            self.vlc=vlc
            v=vlc.libvlc_get_version()
            self.version=v.decode("utf-8",errors="replace") if isinstance(v,bytes) else str(v)
            if not self.version.startswith("3."):raise RuntimeError("Gömülü VLC 3.x gerekir.")
            self.instance=vlc.Instance("--ignore-config","--intf=dummy","--no-video-title-show","--no-osd","--rtsp-tcp","--network-caching=400","--quiet")
            if not self.instance:raise RuntimeError("VLC motoru başlatılamadı.")
        except (Exception,SystemExit) as exc:
            self.detail=f"{type(exc).__name__}: {exc}"
            self.error="Gömülü video motoru başlatılamadı. Cihaz yönetimi kullanılabilir; görüntü ve kayıt için sistem tanılamasını kontrol edin."
    def new(self,widget,source,local=False):
        if not self.instance: raise RuntimeError(self.error)
        widget.update_idletasks()
        p=self.instance.media_player_new()
        preview=None
        try:
            m=self.instance.media_new_path(source) if local else self.instance.media_new(source)
            try:p.set_media(m)
            finally:m.release()
            if sys.platform=="win32":p.set_hwnd(widget.winfo_id())
            elif sys.platform=="darwin":
                from mac_video import MemoryPlayer, MemoryPreview
                preview=MemoryPreview(self.vlc,p,widget)
                preview.set_visible(self.is_visible(widget))
            else:p.set_xwindow(widget.winfo_id())
            p.video_set_mouse_input(False);p.video_set_key_input(False)
            p.audio_set_mute(not local)
            if p.play()==-1:raise RuntimeError("Oynatma başlatılamadı.")
        except Exception as exc:
            try:p.stop();p.release()
            finally:
                if preview:preview.close()
            raise RuntimeError("Oynatma başlatılamadı.") from exc
        if preview:
            wrapped=MemoryPlayer(p,preview)
            self.previews.append(wrapped)
            return wrapped
        return p

    def is_visible(self,widget):
        if self.active_container is None:return True
        path=str(widget); base=self.active_container
        return path==base or path.startswith(base+".")

    def set_active_container(self,container):
        self.active_container=str(container)
        for player in self.previews:
            player.preview.set_visible(self.is_visible(player.preview.widget))

    def record(self, source, path):
        """Open a second authorized RTSP session and remux its media to TS."""
        if not self.instance: raise RuntimeError(self.error)
        dst=Path(path).resolve().as_posix()
        if any(c in dst for c in ("'",'"',"{","}",",","\n","\r","=","#",";","|")):
            raise ValueError("Geçersiz kayıt dosyası yolu.")
        p=self.instance.media_player_new()
        m=self.instance.media_new(source)
        try:
            m.add_option(":sout=#std{access=file,mux=ts,dst='"+dst+"'}")
            m.add_option(":no-sout-keep")
            p.set_media(m)
        finally: m.release()
        if p.play()==-1:
            p.release(); raise RuntimeError("Yerel kayıt oturumu başlatılamadı.")
        return p
    def stop(self,p):
        if p is None: return
        preview=next((player for player in self.previews if player is p),None)
        try:p.stop()
        except Exception:pass
        try:p.release()
        except Exception:pass
        if preview:
            preview.preview.close()
            self.previews.remove(preview)
    def close(self):
        for player in list(self.previews):self.stop(player)
        if self.instance:
            try:self.instance.release()
            except Exception:pass
            self.instance=None
