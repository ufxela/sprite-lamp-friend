"""
Integration glue - reusable pipeline

Camera -> Calibration -> Room -> Lamp -> Sprite + Voice + Plug

Designed to be testable without hardware (use mock configs).

Run: python src/main.py --config ../config.yaml
"""
import time, argparse, threading, asyncio
from pathlib import Path
import sys
sys.path.append(str(Path(__file__).parent))

from config import load_config
from camera import get_camera
from calibration import ProjectorCameraCalibrator
from room import RoomAnalyzer
from lamp import LampDetector
from projector import ProjectorDisplay
from sprite import SpriteAnimator
from smart_plug import get_plug
from voice import VoiceRouter

class SpriteSystem:
    def __init__(self, cfg_path="config.yaml"):
        self.cfg = load_config(cfg_path)
        self.camera = get_camera(self.cfg.system)
        self.projector = ProjectorDisplay(self.cfg.system)
        self.calibrator = ProjectorCameraCalibrator(self.projector, self.camera, save_path=self.cfg.paths.get("calibration_file","data/calibration/homography.npz"))
        self.room_analyzer = RoomAnalyzer(self.camera, self.projector, self.calibrator, scene_path=self.cfg.paths.get("room_scene_file","data/room/scene.json"))
        self.plug = get_plug(self.cfg.smart_plug)
        self.lamp_detector = LampDetector(self.camera, self.plug, self.calibrator)
        self.sprite = SpriteAnimator(self.projector)
        self.voice = VoiceRouter(self.cfg.voice, self.on_voice_command)
        self.lamp_loc = None
        self.scene = None
        self.cloud_link = None
        self.cloud_voice = None
        self.cloud_thread = None

    def setup(self):
        print("[System] Starting camera...")
        self.camera.start()
        print("[System] Loading calibration...")
        H, Hinv = self.calibrator.load()
        if H is None:
            print("[System] No calibration, run calibration mode")
        print("[System] Analyzing room...")
        self.scene = self.room_analyzer.analyze()
        self.sprite.set_scene(self.scene)
        print("[System] Locating lamp...")
        self.lamp_loc = self.lamp_detector.locate()
        if self.lamp_loc:
            proj = self.lamp_loc.get("projector", [self.projector.w//2, self.projector.h//2])
            self.sprite.set_lamp(proj)
            print(f"[System] Lamp at cam={self.lamp_loc['camera']} proj={proj}")

        # cloud setup if enabled - runs in background thread with its own asyncio loop
        cloud_cfg = getattr(self.cfg, "cloud", None)
        if cloud_cfg and getattr(cloud_cfg, "enabled", False):
            try:
                from cloud import CloudLink, RpcHandler
                # voice cloud optional
                from cloud.rpc_handler import RpcHandler as RH
                print(f"[Cloud] Starting link to {getattr(cloud_cfg,'relay_url','ws://localhost:8000/ws/device')} device {getattr(cloud_cfg,'device_id','pi-11x11')}")
                # rpc handler injects our local objects + voice inject for downlink test
                def voice_inject(txt):
                    # reuse on_voice_command pathway so cloud text uses same intent parser
                    from voice.wakeword import parse_intent, VoiceCommand
                    intent = parse_intent(txt)
                    if intent!="unknown":
                        self.on_voice_command(VoiceCommand(text=txt,intent=intent,confidence=0.9,source="cloud"))
                self._rpc = RH(plug=self.plug, sprite=self.sprite, projector=self.projector, room_analyzer=self.room_analyzer, calibrator=self.calibrator, lamp_detector=self.lamp_detector, voice_inject=voice_inject)

                async def on_downlink(msg):
                    # msg is dict from relay (cmd)
                    ack = await self._rpc.handle(msg)
                    if self.cloud_link:
                        await self.cloud_link.send(ack)

                # convert cfg to dict for CloudLink
                if hasattr(cloud_cfg, "model_dump"):
                    cdict = cloud_cfg.model_dump()
                else:
                    cdict = dict(cloud_cfg) if isinstance(cloud_cfg, dict) else {"relay_url":getattr(cloud_cfg,"relay_url",""),"token_path":getattr(cloud_cfg,"token_path",""),"device_id":getattr(cloud_cfg,"device_id","")}
                self.cloud_link = CloudLink(cdict, on_downlink=on_downlink)

                # cloud voice listener (hey sprite on glasses BT headset)
                if getattr(cloud_cfg, "wake_word_enabled", True):
                    try:
                        from cloud.cloud_voice import CloudVoiceListener
                        vcfg = getattr(self.cfg, "voice", None)
                        if hasattr(vcfg,"model_dump"):
                            vdict = vcfg.model_dump()
                        elif isinstance(vcfg, dict):
                            vdict = vcfg
                        else:
                            vdict = {"wake_word":getattr(vcfg,"wake_word","hey sprite"),"wake_threshold":getattr(vcfg,"wake_threshold",0.5),"whisper_model":getattr(vcfg,"whisper_model","tiny.en"),"mic_device":getattr(vcfg,"mic_device","auto")}
                        # on_text sends to local intent path + will also be uplinked in listener itself
                        def on_text_fn(text, meta):
                            from voice.wakeword import parse_intent, VoiceCommand
                            intent = parse_intent(text)
                            if intent!="unknown":
                                self.on_voice_command(VoiceCommand(text=text,intent=intent,confidence=meta.get("confidence",0.7),source="cloud_voice"))
                        self.cloud_voice = CloudVoiceListener(vdict, cloud_link=self.cloud_link, on_text=on_text_fn)
                        self.cloud_voice.start()
                    except Exception as e:
                        print(f"[Cloud][Voice] failed to start {e}, continuing without wake")

                def run_loop():
                    asyncio.run(self.cloud_link.run_forever())
                self.cloud_thread = threading.Thread(target=run_loop, daemon=True)
                self.cloud_thread.start()
                print("[Cloud] Link thread started - outbound only, no ports")
            except Exception as e:
                print(f"[Cloud] init failed {e}, continuing with local only fallback")
        else:
            print("[Cloud] Disabled - using local http://pi.local:8080/api/voice fallback")

    def on_voice_command(self, cmd):
        print(f"[Voice] {cmd.text} -> {cmd.intent} ({cmd.source})")
        if cmd.intent == "lamp_on":
            self.do_lamp_on()
        elif cmd.intent == "lamp_off":
            self.do_lamp_off()
        elif cmd.intent == "hey_sprite":
            self.do_hi()

    def do_lamp_on(self):
        def _tap_action():
            try:
                self.plug.turn_on_sync()
                print("[Action] Lamp ON")
            except Exception as e:
                print(f"[Action] plug on failed {e}")
        # run animation in thread so voice stays responsive
        threading.Thread(target=self.sprite.animate_to_lamp, kwargs={"duration":2.2,"on_tap":_tap_action}, daemon=True).start()

    def do_lamp_off(self):
        def _tap():
            try: self.plug.turn_off_sync()
            except: pass
        threading.Thread(target=self.sprite.animate_to_lamp, kwargs={"duration":2.0,"on_tap":_tap}, daemon=True).start()

    def do_hi(self):
        # wave animation placeholder
        self.projector.show_color((50,0,100))
        time.sleep(0.5)
        self.projector.show_color((0,0,0))

    def run_forever(self):
        self.setup()
        self.voice.start()
        print("[System] Ready. Say 'Hey Sprite turn my light on'")
        # Web UI if enabled
        if self.cfg.web_ui.get("enabled", True):
            from flask import Flask, jsonify, Response, request
            app = Flask(__name__)
            @app.route("/api/voice", methods=["POST"])
            def voice_api():
                data = request.json or {}
                txt = data.get("text","")
                from voice.wakeword import parse_intent, VoiceCommand
                intent = parse_intent(txt)
                if intent!="unknown":
                    self.on_voice_command(VoiceCommand(text=txt,intent=intent,confidence=0.9,source="web"))
                return jsonify({"ok":True,"intent":intent})
            @app.route("/projection")
            def proj_page():
                # serves HTML that shows /video_feed
                return """<html><body style='margin:0;background:black'>
                <img id='v' style='width:100vw;height:100vh;object-fit:contain' src='/video_feed'>
                <script>setInterval(()=>{v.src='/video_feed?'+Date.now()},100)</script>
                </body></html>"""
            @app.route("/video_feed")
            def feed():
                import cv2
                _, jpeg = cv2.imencode(".jpg", self.projector.get_frame())
                return Response(jpeg.tobytes(), mimetype="image/jpeg")
            @app.route("/api/calibrate", methods=["POST"])
            def calib():
                self.calibrator.calibrate(projector_resolution=self.cfg.system.projector_resolution)
                return jsonify({"ok":True})
            @app.route("/api/scene")
            def scene():
                return jsonify(self.scene or {})
            threading.Thread(target=lambda: app.run(host=self.cfg.web_ui.get("bind","0.0.0.0"), port=self.cfg.web_ui.get("port",8080)), daemon=True).start()

        while True:
            time.sleep(1)

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()
    s = SpriteSystem(args.config)
    s.run_forever()
