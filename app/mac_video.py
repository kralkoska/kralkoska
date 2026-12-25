"""LibVLC 3 memory video output for Tk on macOS.

Only the main Tk thread accesses Tk or Pillow ImageTk. VLC worker threads deliver
a bounded, aligned RV32 surface and publish immutable byte copies. Avoids casting
Tk's platform-specific window identifier to an Objective-C NSView pointer.
"""
from __future__ import annotations
import ctypes as C
import time
import tkinter as tk
from PIL import Image, ImageTk

U = C.POINTER(C.c_uint)
P = C.c_void_p
FORMAT = C.CFUNCTYPE(C.c_uint, C.POINTER(P), P, U, U, U, U)
CLEANUP = C.CFUNCTYPE(None, P)
LOCK = C.CFUNCTYPE(P, P, C.POINTER(P))
UNLOCK = C.CFUNCTYPE(None, P, P, C.POINTER(P))
DISPLAY = C.CFUNCTYPE(None, P, P)

def dimensions(width, height, max_w, max_h):
    if width <= 0 or height <= 0:
        raise ValueError("Geçersiz video ölçüsü.")
    factor = min(1, max_w / width, max_h / height)
    w, h = max(1, round(width * factor)), max(1, round(height * factor))
    return w, h, ((w*4+31)//32)*32, ((h+31)//32)*32

class FrameBuffer:
    """Pure frame negotiation and thread-safe publication; no GUI operations."""
    def __init__(self, max_w=1280, max_h=720, fps=15):
        self.max_w, self.max_h = max_w, max_h
        self.interval = 1/fps
        self.buffer = None
        self.address = 0
        self.shape = None
        self.latest = None
        self.last = 0.0
        self.visible = True
        self.callbacks = (FORMAT(self.format), CLEANUP(self.cleanup),
                          LOCK(self.lock), UNLOCK(self.unlock), DISPLAY(self.display))
    def format(self, opaque, chroma, width, height, pitch, lines):
        try:
            w,h,p,l = dimensions(width[0],height[0],self.max_w,self.max_h)
            self.buffer = C.create_string_buffer(p*l+31)
            self.address = (C.addressof(self.buffer)+31) & ~31
            self.shape = (w,h,p)
            C.memmove(chroma,b"RV32",4)
            width[0],height[0],pitch[0],lines[0] = w,h,p,l
            self.latest = None
            self.last = 0.0
            return 1
        except Exception:
            return 0
    def cleanup(self, opaque):
        self.buffer = None
        self.address = 0
        self.shape = None
    def lock(self, opaque, planes):
        planes[0] = self.address
        return self.address
    def unlock(self, opaque, picture, planes):
        # Publish a frame while the decoder's picture is still locked to us.
        # Keep only the most recent preview; there is no unbounded frame queue.
        now = time.monotonic()
        if self.address and self.shape and self.visible and now-self.last >= self.interval:
            w,h,p = self.shape
            self.latest = (self.shape, C.string_at(self.address,p*h))
            self.last = now
    def display(self, opaque, picture):
        pass
    @staticmethod
    def image(frame):
        (w,h,p),data = frame
        return Image.frombytes("RGB",(w,h),data,"raw","BGRX",p,1)

def register_callbacks(vlc,player,frame_buffer):
    fmt,cleanup,lock,unlock,display=frame_buffer.callbacks
    set_cb=C.CFUNCTYPE(None,P,LOCK,UNLOCK,DISPLAY,P)(("libvlc_video_set_callbacks",vlc.dll))
    set_fmt=C.CFUNCTYPE(None,P,FORMAT,CLEANUP)(("libvlc_video_set_format_callbacks",vlc.dll))
    set_cb(player,lock,unlock,display,None)
    set_fmt(player,fmt,cleanup)

class MemoryPreview:
    def __init__(self, vlc, player, widget):
        self.widget = widget
        self.player = player
        self.token = None
        self.photo = None
        self.rendered = None
        self.render_size = None
        self.visible = True
        w,h=widget.winfo_width(),widget.winfo_height()
        max_w=min(1280,max(320,w if w>1 else 960))
        max_h=min(720,max(180,h if h>1 else 540))
        self.frames = FrameBuffer(max_w,max_h)
        self.label = tk.Label(widget,bg="#0d1720",bd=0,highlightthickness=0)
        self.label.place(x=0,y=0,relwidth=1,relheight=1)
        # Reuse the existing tile's bindings, preserving single/double click.
        self.label.bindtags((str(self.label),str(widget)) + self.label.bindtags()[1:])
        try:
            register_callbacks(vlc,player,self.frames)
            self.token=widget.after(67,self.tick)
        except Exception:
            self.label.destroy()
            raise
    def set_visible(self, value):
        self.visible=bool(value)
        self.frames.visible=self.visible
    def tick(self):
        self.token=None
        try:
            if not self.widget.winfo_exists():
                return
            frame=self.frames.latest
            size=(self.widget.winfo_width(),self.widget.winfo_height())
            if self.visible and self.widget.winfo_viewable() and frame is not None and (frame is not self.rendered or size!=self.render_size):
                image=self.frames.image(frame)
                factor=min(max(1,size[0])/image.width,max(1,size[1])/image.height)
                fitted=(max(1,round(image.width*factor)),max(1,round(image.height*factor)))
                if fitted!=image.size:image=image.resize(fitted,Image.Resampling.BILINEAR)
                self.photo=ImageTk.PhotoImage(image,master=self.widget)
                self.label.configure(image=self.photo)
                self.rendered=frame
                self.render_size=size
            self.token=self.widget.after(67,self.tick)
        except tk.TclError:
            return
    def snapshot(self,path):
        frame=self.frames.latest
        if frame is None:return -1
        try:
            self.frames.image(frame).save(path,format="PNG")
            return 0
        except (OSError,ValueError):
            return -1
    def close(self):
        # The engine stops/releases the libvlc player before disposing callbacks.
        self.frames.visible=False
        if self.token is not None:
            try:self.widget.after_cancel(self.token)
            except tk.TclError:pass
        self.token=None
        try:self.label.destroy()
        except tk.TclError:pass
        self.photo=None
        self.rendered=None
        self.frames.latest=None

class MemoryPlayer:
    def __init__(self, raw, preview):
        self.raw=raw
        self.preview=preview
    def __getattr__(self,key):
        return getattr(self.raw,key)
    def video_take_snapshot(self,num,path,width,height):
        return self.preview.snapshot(path)
