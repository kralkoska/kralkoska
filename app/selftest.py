"""Offline decoder gate. No vault, cameras, authentication, or network requests."""
import json
import sys
import time
from pathlib import Path
import tkinter as tk
from player import Engine
from mac_video import FrameBuffer,register_callbacks

def decode_clip(engine,path):
    frames=FrameBuffer(320,180,15)
    player=engine.instance.media_player_new()
    start=time.monotonic()
    try:
        media=engine.instance.media_new_path(str(path))
        try:
            media.add_option(":no-audio")
            player.set_media(media)
        finally:media.release()
        register_callbacks(engine.vlc,player,frames)
        if player.play()!=0:raise RuntimeError("Test klibi başlatılamadı.")
        while time.monotonic()-start<12:
            frame=frames.latest
            if frame is not None:
                image=frames.image(frame)
                if any(high-low>10 for low,high in image.getextrema()):
                    return {"decoded":True,"width":image.width,"height":image.height}
            if player.get_state()==engine.vlc.State.Error:break
            time.sleep(.04)
        raise RuntimeError(f"Kod çözümü başarısız: {player.get_state()}")
    finally:
        # Retain frame callback objects until after release.
        try:player.stop()
        finally:player.release()

def run(report_file):
    report={"ok":False,"version":"3.0.0","platform":sys.platform}
    engine=None
    try:
        # Tcl and Python library linkage; no display/server connection is required.
        report["tk"]=str(tk.Tcl().call("info","patchlevel"))
        engine=Engine()
        report["vlc"]=engine.version
        if not engine.instance:raise RuntimeError(engine.detail or engine.error)
        base=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parents[1]))
        report["codecs"]={}
        for codec in ("h264","h265"):
            report["codecs"][codec]=decode_clip(engine,base/"samples"/f"test-{codec}.mp4")
        report["ok"]=True
    except Exception as exc:
        report["error"]=f"{type(exc).__name__}: {exc}"
    finally:
        if engine:engine.close()
        Path(report_file).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return 0 if report["ok"] else 1
