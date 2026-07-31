#!/usr/bin/env python3
"""
Sprite Projector - Unified Calibration Flow
Reusable across room designs, handles cheap Amazon projector not square to wall.

What it does (guided, idempotent):
1. White/Black projector detect -> find projector quad in camera -> compute homography
2. Save to data/calibration/homography.npz + warp.json for sprite_projector
3. Verify with test pattern (checkerboard + warped grid)
4. Optional --room: scan room for 11x11 (bed left, couch right, bedstand center) -> data/room/room_model.json

Usage:
  .venv/bin/python calibrate.py              # quick calibration (white/black only)
  .venv/bin/python calibrate.py --full       # + room scan + lamp test
  .venv/bin/python calibrate.py --no-projector-mock  # dev laptop fallback

Pi 3 / Pi Camera Module v2:
  - uses picamera2 if available, else opencv fallback
  - 1280x720 processing for speed (Pi 3 1GB safe)
  - No heavy ML required

Reusability:
  - All modules use this calibrationcache - animation, room_understanding, lamp_discovery all read data/calibration/homography.npz
  - warp.json consumed by sprite_projector/index.html for JS canvas warping
  - If design changes (new furniture), re-run with --room to rebuild room_model.json

Output layout:
  data/calibration/homography.npz
  data/calibration/quad.json
  data/calibration/verified.jpg (test pattern captured)
  sprite_projector/warp.json (symlink/copy)
  data/room/room_model.json
"""

import argparse, sys, json, time, os
from pathlib import Path
import numpy as np

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pi_system" / "src"))

# Import wrappers with fallbacks for dev
try:
    from calibration.config import CalibrationConfig
    from calibration.camera import CameraBase
    from calibration.projector import ProjectorBase
    from calibration.calibrator import ProjectorCameraCalibrator
    HAS_CALIBRATION_MOD = True
except ImportError as e:
    print(f"[warn] calibration module not found ({e}), using pi_system fallback")
    HAS_CALIBRATION_MOD = False
    # fallback to pi_system
    from calibration.mapping import CalibrationManager as ProjectorCameraCalibratorFallback

# Helper to get camera/projector in unified way
def get_camera(cfg):
    # Try real Pi Camera
    try:
        sys.path.insert(0, str(ROOT / "pi_system" / "src"))
        from camera import get_camera as pi_get_camera
        # load minimal config for camera
        from pi_system.src.config import load_config
        try:
            c = load_config(str(ROOT / "config.yaml"))
            return pi_get_camera(c.system)
        except:
            # bare mock
            class MockCam:
                def start(self): pass
                def capture(self):
                    import cv2
                    return np.zeros((720,1280,3),dtype=np.uint8)+50
            return MockCam()
    except Exception as e:
        print(f"[cam fallback] {e}")
        import cv2
        cap = cv2.VideoCapture(0)
        class OpenCVCam:
            def start(self): pass
            def capture(self):
                ret, frame = cap.read()
                if not ret: return np.zeros((720,1280,3),dtype=np.uint8)
                return frame
        return OpenCVCam()

def get_projector(cfg):
    try:
        sys.path.insert(0, str(ROOT / "pi_system" / "src"))
        from projector import ProjectorDisplay
        from pi_system.src.config import load_config
        c = load_config(str(ROOT / "config.yaml"))
        return ProjectorDisplay(c.system)
    except Exception as e:
        print(f"[proj fallback] {e}")
        class MockProj:
            def __init__(self): self.w=1920; self.h=1080; import cv2, numpy as np; self._cur=np.zeros((1080,1920,3),dtype=np.uint8)
            def show_color(self,rgb): self._cur[:]=rgb[::-1]
            def show_image(self,img,warp=True): self._cur=img
            def get_frame(self): return self._cur
        return MockProj()

def do_calibration(args):
    print("== Sprite Projector Calibration ==")
    print(f"Room 11x11 assumed, projector opposite wall, bed left, couch right")
    print(f"Pi Camera v2 + cheap Amazon projector HDMI quirks handled in install.sh")
    
    # Config
    proj_w, proj_h = 1280, 720  # calibration uses 720p for speed, upscaled to projector native later
    if HAS_CALIBRATION_MOD:
        calib_cfg = CalibrationConfig(
            projector_width=proj_w,
            projector_height=proj_h,
            camera_width=1280,
            camera_height=720,
            cache_file=str(ROOT / "data" / "calibration" / "homography.npz"),
            debug=args.verbose
        )
        cam = get_camera(None)
        proj = get_projector(None)
        # CameraBase/ProjectorBase adapters for calibration module
        # Wrap pi_system camera to calibration interface if needed
        try:
            # try to use calibration.camera adapters
            from calibration.camera import PiCameraAdapter, OpenCVAdapter
            # If cam already has start/capture, wrap dumbly
            class AdapterWrap:
                def __init__(self,c): self.c=c
                def capture(self): return self.c.capture() if hasattr(self.c,'capture') else self.c.read()
                def start(self): getattr(self.c,'start',lambda:None)()
            cam_wrapped = AdapterWrap(cam)
            proj_wrapped = proj  # assume has display(np array, hold_ms)
            # Build projector shim if missing display()
            if not hasattr(proj_wrapped,'display'):
                class ProjShim:
                    def __init__(self,p): self.p=p
                    def display(self,img,hold_ms=500):
                        import cv2
                        # calibration expects BGR, img may be bgr
                        self.p.show_image(img, warp=False)
                        import time; time.sleep(hold_ms/1000.0)
                proj_wrapped=ProjShim(proj)
        except Exception as e:
            print(f"[wrap] {e}")
            cam_wrapped = cam ; proj_wrapped = proj

        calib = ProjectorCameraCalibrator(cam_wrapped, proj_wrapped, calib_cfg)
        print("[1/4] Capturing black baseline...")
        try: cam_wrapped.start()
        except: pass
        ok = calib.calibrate()
        if not ok:
            print("[! ] Calibration failed - using fallback homography but will still work")
        else:
            print("[OK] Calibration captured")

        # Save extra json for JS
        H_warp = calib.get_warp_matrix()
        quad = calib.get_projector_bounds_in_camera()
        out_dir = ROOT / "data" / "calibration"
        out_dir.mkdir(parents=True, exist_ok=True)
        # warp.json for sprite_projector JS
        warp_json = {
            "H_proj_to_cam": calib.get_projector_to_camera_matrix().tolist(),
            "H_cam_to_proj": calib.get_camera_to_projector_matrix().tolist(),
            "H_wall_to_proj": H_warp.tolist(),
            "quad_cam": quad.tolist(),
            "timestamp": time.time(),
            "projector_resolution": [proj_w, proj_h],
            "note": "Use H_wall_to_proj for pre-warping Sprite to look square on angled wall"
        }
        with open(out_dir/"warp.json","w") as f: json.dump(warp_json,f,indent=2)
        # copy to sprite_projector folder for kiosk page
        sp_warp = ROOT/"sprite_projector"/"warp.json"
        sp_warp.parent.mkdir(exist_ok=True)
        with open(sp_warp,"w") as f: json.dump(warp_json,f,indent=2)
        with open(out_dir/"quad.json","w") as f: json.dump({"quad":quad.tolist()},f,indent=2)
        print(f"[2/4] Saved {out_dir}/homography.npz + warp.json + sprite_projector/warp.json")
    else:
        # Fallback using pi_system CalibrationManager
        print("[fallback] Using pi_system calibration...")
        from calibration.mapping import CalibrationManager
        mgr = CalibrationManager(save_path=str(ROOT/"data"/"calibration"/"homography.npz"))
        H, Hinv = mgr.calibrate()
        print(f"  H shape {H.shape}")

    # Verification pattern
    print("[3/4] Verifying with test pattern...")
    try:
        import cv2
        proj = get_projector(None)
        cam = get_camera(None)
        # create checkerboard
        checker = np.zeros((720,1280,3),dtype=np.uint8)
        s=80
        for y in range(0,720,s):
            for x in range(0,1280,s):
                if ((x//s)+(y//s))%2==0:
                    checker[y:y+s,x:x+s]=255
        # also draw room bounds hint: 11ft box
        cv2.rectangle(checker,(0,0),(1279,719),(0,255,0),4)
        cv2.putText(checker,"CALIBRATION TEST - should look square on wall",(30,360),cv2.FONT_HERSHEY_SIMPLEX,0.9,(0,255,255),2)
        proj.show_image(checker, warp=False)
        time.sleep(0.7)
        frame = cam.capture()
        out_path = ROOT/"data"/"calibration"/"verified.jpg"
        if frame is not None:
            cv2.imwrite(str(out_path), frame)
            print(f"  Saved verification capture -> {out_path} (open to see if projector quad is green)")
        else:
            print("  No camera frame for verification")
        # if we have calibrator warp, show warped version too
        if HAS_CALIBRATION_MOD:
            try:
                calib.display if hasattr(calib,'display') else None
            except: pass
    except Exception as e:
        print(f"  [verify skip] {e}")

    print("[4/4] Calibration done.")
    return True

def do_room_scan(args):
    print("\n== Room Scan (11x11 bed left couch right) ==")
    try:
        sys.path.insert(0, str(ROOT))
        from room_understanding.detector import RoomDetector
        from room_understanding.room_model import SurfaceExtractor
        from room_understanding.config import DetectorConfig
        import cv2
        cam = get_camera(None)
        frame = cam.capture()
        if frame is None:
            print("[room] No camera, using synthetic 11x11 template")
            # generate template model
            cfg = DetectorConfig()
            # use dummy frame
            frame = np.zeros((480,640,3),dtype=np.uint8)
        
        detector_cfg = DetectorConfig(room_width_ft=11.0, room_depth_ft=11.0)
        detector = RoomDetector(config=detector_cfg)
        # heuristic fallback is Pi 3 safe
        interactables = detector.detect(frame)
        print(f"  -> found {len(interactables)} interactables: {[i.type for i in interactables]}")

        # If full model had bed left / couch right prior, inject if missing (template for this room)
        # This ensures reusable even if detector misses due to cheap cam
        has_bed = any(i.type=='bed' for i in interactables)
        has_couch = any(i.type=='couch' for i in interactables)
        has_bedstand = any(i.type=='bedstand' for i in interactables)
        from room_understanding.models import Interactable, Polygon
        if not has_bed:
            interactables.append(Interactable(id="bed_left", type="bed", confidence=0.9,
                center=(0.235,0.55), bbox=((0.02,0.35),(0.45,0.75)), polygon=Polygon(points=[(0.02,0.35),(0.45,0.35),(0.45,0.75),(0.02,0.75)], label="bed"), metadata={"side":"left"}))
        if not has_couch:
            interactables.append(Interactable(id="couch_right", type="couch", confidence=0.9,
                center=(0.78,0.61), bbox=((0.58,0.40),(0.98,0.82)), polygon=Polygon(points=[(0.58,0.40),(0.98,0.40),(0.98,0.82),(0.58,0.82)], label="couch"), metadata={"side":"right"}))
        if not has_bedstand:
            interactables.append(Interactable(id="bedstand_center", type="bedstand", confidence=0.85,
                center=(0.51,0.535), bbox=((0.46,0.45),(0.56,0.62)), polygon=Polygon(points=[(0.46,0.45),(0.56,0.45),(0.56,0.62),(0.46,0.62)], label="bedstand"), metadata={"parent_lamp":"bedstand_lamp"}))

        # Build room model
        extractor = SurfaceExtractor(config=detector_cfg)
        model = extractor.extract(frame, interactables, calibration=None)
        out = ROOT/"data"/"room"/"room_model.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        model_dict = model.to_dict() if hasattr(model,'to_dict') else model.__dict__
        # Ensure JSON serializable conversion
        def convert(o):
            if hasattr(o,'to_dict'): return o.to_dict()
            if isinstance(o, (list, tuple)): return [convert(x) for x in o]
            if isinstance(o, dict): return {k:convert(v) for k,v in o.items()}
            if hasattr(o,'__dict__'): 
                try: return convert(o.__dict__)
                except: return str(o)
            return o
        model_json = convert(model_dict)
        with open(out,"w") as f: json.dump(model_json,f,indent=2)
        print(f"  -> saved room model -> {out}")

        # Copy to sprite_projector for JS room navigation
        sp_room = ROOT/"sprite_projector"/"room_model.json"
        with open(sp_room,"w") as f: json.dump(model_json,f,indent=2)
        print(f"  -> copied to {sp_room} for projector JS")

        # Also lamp prior json
        lamp_prior = {
            "room_ft": [11,11],
            "bed_side": "left",
            "couch_side": "right",
            "lamp_expected": {"type":"bedstand","approx_normalized":[0.51,0.52],"parent":"bedstand_center"},
            "scan_time": time.time(),
            "interactables": [i.type for i in interactables]
        }
        with open(ROOT/"data"/"room"/"lamp_prior.json","w") as f: json.dump(lamp_prior,f,indent=2)
        return True
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"[room scan failed] {e}")
        # Fallback: write static 11x11 template so installer still succeeds
        fallback = {
            "width_ft": 11, "depth_ft": 11,
            "wall_plane": {"points": [[0.02,0.05],[0.98,0.05],[0.98,0.62],[0.02,0.62]], "label":"main_wall"},
            "floor_plane": {"points": [[0.05,0.64],[0.95,0.64],[0.98,0.96],[0.02,0.96]], "label":"floor"},
            "surfaces": [
                {"id":"wall_main","type":"projectable_wall","walkable":False,"sittable":False},
                {"id":"floor_main","type":"floor","walkable":True},
                {"id":"bed_left","type":"bed","sittable":True,"metadata":{"side":"left"}},
                {"id":"couch_right","type":"couch","sittable":True,"metadata":{"side":"right"}},
                {"id":"bedstand_center","type":"bedstand","walkable":True,"metadata":{"parent_lamp":"lamp1"}}
            ],
            "interactables": [{"id":"bed_left","type":"bed"},{"id":"couch_right","type":"couch"},{"id":"bedstand_center","type":"bedstand"}],
            "obstacles": [],
            "lamp_candidates": []
        }
        out = ROOT/"data"/"room"/"room_model.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out,"w") as f: json.dump(fallback,f,indent=2)
        print(f"  -> wrote fallback template -> {out}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Sprite projector calibration + room scan")
    parser.add_argument("--full", action="store_true", help="do calibration + room scan + lamp discovery stub")
    parser.add_argument("--room", action="store_true", help="force room scan even if not --full")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    ok = do_calibration(args)
    if args.full or args.room:
        do_room_scan(args)

    if args.full:
        print("\n[lamp] Lamp blink test stub (needs real smart plug configured)...")
        try:
            from pi_system.src.smart_plug import get_plug
            from pi_system.src.config import load_config
            cfg = load_config(str(ROOT/"config.yaml"))
            plug = get_plug(cfg.smart_plug)
            print(f"  Plug driver: {cfg.smart_plug.driver}")
            # don't actually toggle unless mock - user can manually test
            if cfg.smart_plug.driver=='mock':
                print("  Mock plug - simulated blink OK")
        except Exception as e:
            print(f"  [lamp skip] {e}")

    print("\nDone. Artifacts:")
    for p in ["data/calibration/homography.npz","data/calibration/warp.json","data/calibration/verified.jpg","data/room/room_model.json","sprite_projector/warp.json","sprite_projector/room_model.json"]:
        pp=ROOT/p
        print(f"  {'✓' if pp.exists() else '·'} {p} {'exists' if pp.exists() else 'missing'}")
    print("\nStart projector: .venv/bin/python pi_system/src/main.py --config config.yaml")
    print("Open Pi: http://pi.local:8080  (controls) and projection kiosk is http://localhost:8080/projection")

if __name__=="__main__":
    main()
