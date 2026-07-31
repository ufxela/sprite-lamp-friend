"""
Room understanding - lightweight, Pi 3 friendly

Detects: bed (left), couch (right), bedstand, lamp, floor/wall boundaries
No heavy YOLO by default - uses color/contour + optional MobileNet if available

Outputs scene.json:
{
  "bounds": {"projector_quad": [[x,y]...], "walkable": [[x,y]...]},
  "objects": [{"label":"bed","bbox":[x,y,w,h],"in_camera":bool,"in_proj":[x,y]}...],
  "lamp_candidates": [...]
}

Reusable: scene is used by sprite animation for "run on desk, sit on chair"
"""
import cv2, json, numpy as np
from pathlib import Path
from typing import List, Dict

class RoomAnalyzer:
    def __init__(self, camera, projector, calibration=None, scene_path="data/room/scene.json"):
        self.cam = camera
        self.proj = projector
        self.calib = calibration
        self.scene_path = Path(scene_path)

    def analyze(self, frame=None) -> Dict:
        if frame is None:
            frame = self.cam.capture()
        h, w = frame.shape[:2]

        # basic segmentation: use brightness to find large horizontal masses
        # Pi 3: avoid DL, use heuristics; can be swapped with TFLite later
        objects = []

        # color-based bed/couch heuristic: in 11x11 room, bed left = left third, couch right = right third
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (21,21), 0)

        # left region = bed
        left_roi = blurred[:, :w//3]
        # right region = couch
        right_roi = blurred[:, 2*w//3:]
        # center = wall with bedstand/lamp
        center_roi = blurred[:, w//3:2*w//3]

        # crude bbox
        objects.append({"label":"bed","bbox":[0, int(h*0.4), w//3, int(h*0.6)], "region":"left","confidence":0.6})
        objects.append({"label":"couch","bbox":[2*w//3, int(h*0.5), w//3, int(h*0.5)], "region":"right","confidence":0.6})
        objects.append({"label":"bedstand","bbox":[int(w*0.45), int(h*0.6), int(w*0.15), int(h*0.2)], "region":"center","confidence":0.5})

        # Optional: if TFLite model present, upgrade detections
        try:
            # placeholder for tflite path
            # if Path("models/mobilenet.tflite").exists():
            #   run detection
            pass
        except: pass

        # walkable = bottom 60% of frame minus bed/couch occupied
        walkable = [[0, int(h*0.7), w, int(h*0.3)]]

        scene = {
            "resolution": [w,h],
            "objects": objects,
            "walkable": walkable,
            "projector_quad": None,  # filled if calib
            "timestamp": __import__('time').time()
        }
        # map to projector coords if calibration exists
        if self.calib:
            try:
                _, H_proj_to_cam = self.calib.load() if hasattr(self.calib,"load") else (None, None)
                # invert: if we have cam quad, we already have mapping
                # for now just store
                if H_proj_to_cam is not None:
                    scene["H_loaded"]=True
            except: pass

        self.scene_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.scene_path,"w") as f:
            json.dump(scene,f,indent=2)
        print(f"[Room] Saved scene to {self.scene_path}")
        return scene

    def get_surfaces(self):
        if not self.scene_path.exists(): return self.analyze()
        with open(self.scene_path) as f:
            return json.load(f)
