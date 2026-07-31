"""
rpc_handler.py
Handles downlink msgs from cloud relay -> local Pi actions.

Cmds:
{"cmd":"lamp.on"} / {"cmd":"lamp.on","id":"bedstand"} -> plug.turn_on_sync()
{"cmd":"lamp.off"}
{"cmd":"scene.scan"} -> room analyzer + returns scene json
{"cmd":"calibrate"} -> calibrator calibrate
{"cmd":"sprite.say","text":"hi there"} -> projector? speak? bubble
{"cmd":"sprite.tap","target":"lamp"} -> animation to lamp with tap
{"cmd":"sprite.move","x":0.5,"y":0.8}
{"cmd":"voice.test","text":"hey sprite turn my light on"} -> inject voice pipeline
{"cmd":"ping"} -> pong

All returns ack via cloud link {"type":"ack","id":msg_id,"ok":bool,...}

Reusable:
- plug, sprite, room_analyzer, calibrator, lamp_detector, projector are injected, any may be None (safe degrade)
- no hardcoding of one relay
- ack data includes ok, lux etc when available

Pi 3 safe: sync wrappers, no heavy alloc.
"""
import time
import logging
from typing import Dict, Any, Callable, Optional

log = logging.getLogger("rpc")

class RpcHandler:
    def __init__(self, plug=None, sprite=None, projector=None, room_analyzer=None, calibrator=None, lamp_detector=None, voice_inject: Callable[[str],None]=None):
        self.plug = plug
        self.sprite = sprite
        self.projector = projector
        self.room_analyzer = room_analyzer
        self.calibrator = calibrator
        self.lamp_detector = lamp_detector
        self.voice_inject = voice_inject

    async def handle(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """Return ack dict, caller should send via link"""
        cmd = msg.get("cmd") or msg.get("type")
        mid = msg.get("id") or msg.get("msg_id")
        # strip "type" that overlaps voice
        if cmd in ("voice","heartbeat","register","registered","event"):
            # not a rpc cmd
            return {"type":"ack","id":mid,"ok":True,"ignored":True}

        log.info(f"[RPC] {cmd} {msg}")
        try:
            if cmd in ("lamp.on","lamp_on","turn_on"):
                lamp_id = msg.get("id") or msg.get("lamp") or "lamp"
                if self.plug:
                    try:
                        self.plug.turn_on_sync()
                        ok = True
                    except Exception as e:
                        log.warning(f"plug on err {e}")
                        ok = False
                        return {"type":"ack","id":mid,"ok":False,"err":str(e)}
                else:
                    ok = False
                # sparkle tap animation if sprite present
                if self.sprite and ok:
                    try:
                        # animate_to_lamp uses internal projector; run in thread would be better but we can call directly
                        # we do best effort non-blocking
                        import threading
                        threading.Thread(target=self.sprite.animate_to_lamp, kwargs={"duration":2.0,"on_tap":lambda: None}, daemon=True).start()
                    except Exception as e:
                        log.warning(f"sprite tap err {e}")
                return {"type":"ack","id":mid,"ok":ok,"lamp":lamp_id,"ts":time.time()}

            if cmd in ("lamp.off","lamp_off","turn_off"):
                if self.plug:
                    try:
                        self.plug.turn_off_sync()
                        ok=True
                    except Exception as e:
                        return {"type":"ack","id":mid,"ok":False,"err":str(e)}
                else:
                    ok=False
                if self.sprite:
                    import threading
                    threading.Thread(target=self.sprite.animate_to_lamp, daemon=True).start()
                return {"type":"ack","id":mid,"ok":ok}

            if cmd in ("scene.scan","scan","room.scan"):
                if self.room_analyzer:
                    scene = self.room_analyzer.analyze()
                    return {"type":"ack","id":mid,"ok":True,"scene":scene}
                else:
                    return {"type":"ack","id":mid,"ok":False,"err":"no room analyzer"}

            if cmd in ("calibrate","calib"):
                if self.calibrator:
                    try:
                        H, Hinv = self.calibrator.calibrate(projector_resolution=[1920,1080])
                        return {"type":"ack","id":mid,"ok":True,"calibrated":True}
                    except Exception as e:
                        return {"type":"ack","id":mid,"ok":False,"err":str(e)}
                else:
                    return {"type":"ack","id":mid,"ok":False,"err":"no calibrator"}

            if cmd in ("sprite.say","say"):
                text = msg.get("text","hi")
                # if projector web UI has say bubble, implement via sprite
                try:
                    if self.sprite and hasattr(self.sprite, "say"):
                        self.sprite.say(text)
                    elif self.projector:
                        # placeholder color flash for say
                        self.projector.show_color((100,50,200))
                except Exception as e:
                    log.warning(f"say err {e}")
                return {"type":"ack","id":mid,"ok":True,"said":text}

            if cmd in ("sprite.tap","tap"):
                target = msg.get("target","lamp")
                if self.sprite:
                    import threading
                    threading.Thread(target=self.sprite.animate_to_lamp, daemon=True).start()
                # also plug tap after?
                return {"type":"ack","id":mid,"ok":True,"target":target}

            if cmd in ("sprite.move","move"):
                x = float(msg.get("x",0.5)); y = float(msg.get("y",0.5))
                if self.sprite:
                    try:
                        import asyncio
                        # sprite may be async; we fire thread
                        import threading
                        threading.Thread(target=lambda: self.sprite.move_to(x,y), daemon=True).start()
                    except: pass
                return {"type":"ack","id":mid,"ok":True,"x":x,"y":y}

            if cmd in ("voice.test","voice"):
                txt = msg.get("text") or msg.get("transcript") or ""
                if self.voice_inject:
                    self.voice_inject(txt)
                    return {"type":"ack","id":mid,"ok":True,"injected":txt}
                else:
                    return {"type":"ack","id":mid,"ok":False,"err":"no voice inject"}

            if cmd == "ping":
                return {"type":"pong","id":mid,"ok":True,"ts":time.time()}

            # unknown
            return {"type":"ack","id":mid,"ok":False,"err":"unknown cmd","cmd":cmd}
        except Exception as e:
            log.exception("rpc handle")
            return {"type":"ack","id":mid,"ok":False,"err":str(e),"cmd":cmd}
