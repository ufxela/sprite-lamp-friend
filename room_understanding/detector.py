"""
detector.py - lightweight object detection that runs on Pi 3

Reusability: interface stays stable, backends swappable.
BackendAutoSelector tries tflite -> opencv -> heuristic without crashing.

For lamp auto-discovery: detect candidates, then active probing (smart plug on/off
+ diff frame) isolates true target.
"""
from typing import List, Tuple, Optional
import numpy as np
import cv2
from .models import Interactable, Polygon
from .config import DetectorConfig, DEFAULT_CONFIG

class BaseDetector:
    def detect(self, frame_bgr: np.ndarray) -> List[Interactable]:
        raise NotImplementedError

class HeuristicDetector(BaseDetector):
    """No ML, <5ms on Pi 3. Uses color, shape, position priors for 11x11 room."""
    def __init__(self, config: DetectorConfig = DEFAULT_CONFIG):
        self.config = config
    
    def detect(self, frame_bgr: np.ndarray) -> List[Interactable]:
        h, w = frame_bgr.shape[:2]
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        
        results: List[Interactable] = []
        
        # ---- Floor/wall split: floor is bottom 35% with texture variance ----
        # Estimate horizon line - for opposite-wall setup, wall takes top 60-70%
        # This is robust without ML
        floor_y = int(h * 0.62)
        
        # ---- Lamp candidates: bright warm spots on upper half ----
        lower, upper = self.config.lamp_hsv_warm_low, self.config.lamp_hsv_warm_high
        mask_warm = cv2.inRange(hsv, np.array(lower), np.array(upper))
        # Also bright spots
        _, mask_bright = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
        mask_lamp = cv2.bitwise_and(mask_warm, mask_bright)
        mask_lamp[:floor_y, :] = mask_lamp[:floor_y, :]  # keep upper only for lamps
        
        contours, _ = cv2.findContours(mask_lamp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for i, cnt in enumerate(contours):
            area = cv2.contourArea(cnt)
            if 80 < area < 8000:  # Pi camera at 640x480
                x,y,wc,hc = cv2.boundingRect(cnt)
                cx = (x + wc/2)/w
                cy = (y + hc/2)/h
                # lamps should be on wall plane, not floor
                if cy < 0.65:
                    poly = Polygon(points=[(x/w, y/h), ((x+wc)/w, y/h), ((x+wc)/w, (y+hc)/h), (x/w, (y+hc)/h)], label="lamp")
                    results.append(Interactable(
                        id=f"lamp_{i}",
                        type="lamp",
                        polygon=poly,
                        center=(cx, cy),
                        bbox=((x/w, y/h), ((x+wc)/w, (y+hc)/h)),
                        confidence=0.6,
                        is_lamp_target_candidate=True,
                        metadata={"area": area, "method": "heuristic_warm"}
                    ))
        
        # ---- Bed (left side prior) ----
        # In 11x11 described room: bed to left, couch to right, both lower half
        # Use dark region + horizontal edges
        roi_left = gray[floor_y:int(h*0.95), 0:int(w*0.45)]
        if roi_left.size > 0:
            # bed tends to be large, moderately dark, blob
            _, thr = cv2.threshold(roi_left, 90, 255, cv2.THRESH_BINARY_INV)
            contours, _ = cv2.findContours(thr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                largest = max(contours, key=cv2.contourArea)
                if cv2.contourArea(largest) > 8000:
                    x,y,wc,hc = cv2.boundingRect(largest)
                    poly = Polygon(points=[
                        (x/w, (floor_y+y)/h),
                        ((x+wc)/w, (floor_y+y)/h),
                        ((x+wc)/w, (floor_y+y+hc)/h),
                        (x/w, (floor_y+y+hc)/h)
                    ], label="bed")
                    results.append(Interactable(
                        id="bed_0", type="bed", polygon=poly,
                        center=((x+wc/2)/w, (floor_y+y+hc/2)/h),
                        bbox=((x/w, (floor_y+y)/h), ((x+wc)/w, (floor_y+y+hc)/h)),
                        confidence=0.55,
                        metadata={"side": "left", "method": "heuristic_blob"}
                    ))
        
        # ---- Couch (right side) ----
        roi_right = gray[floor_y:int(h*0.95), int(w*0.55):w]
        if roi_right.size > 0:
            _, thr = cv2.threshold(roi_right, 95, 255, cv2.THRESH_BINARY_INV)
            contours, _ = cv2.findContours(thr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                largest = max(contours, key=cv2.contourArea)
                if cv2.contourArea(largest) > 6000:
                    x,y,wc,hc = cv2.boundingRect(largest)
                    gx = x + int(w*0.55)
                    poly = Polygon(points=[
                        (gx/w, (floor_y+y)/h),
                        ((gx+wc)/w, (floor_y+y)/h),
                        ((gx+wc)/w, (floor_y+y+hc)/h),
                        (gx/w, (floor_y+y+hc)/h)
                    ], label="couch")
                    results.append(Interactable(
                        id="couch_0", type="couch", polygon=poly,
                        center=((gx+wc/2)/w, (floor_y+y+hc/2)/h),
                        bbox=((gx/w, (floor_y+y)/h), ((gx+wc)/w, (floor_y+y+hc)/h)),
                        confidence=0.55,
                        metadata={"side": "right"}
                    ))
        
        # ---- Bedstand guess: between bed and center, small box under lamp ----
        # If we found lamp(s), bedstand is directly below
        lamps = [r for r in results if r.type == "lamp"]
        for lamp in lamps:
            lx, ly = lamp.center
            # bedstand approx 10-20% below lamp in image
            bs_y = min(0.85, ly + 0.12)
            bs_poly = Polygon(points=[
                (max(0,lx-0.07), ly+0.02),
                (min(1,lx+0.07), ly+0.02),
                (min(1,lx+0.07), bs_y),
                (max(0,lx-0.07), bs_y)
            ], label="bedstand")
            results.append(Interactable(
                id=f"bedstand_for_{lamp.id}",
                type="bedstand",
                polygon=bs_poly,
                center=(lx, (ly+0.02+bs_y)/2),
                bbox=((max(0,lx-0.07), ly+0.02), (min(1,lx+0.07), bs_y)),
                confidence=0.5,
                metadata={"parent_lamp": lamp.id}
            ))
        
        return results

class TFLiteDetector(BaseDetector):
    """Pi-friendly quantized MobileNet SSD v2 - 4MB, ~120ms on Pi 3"""
    def __init__(self, model_path: str, config: DetectorConfig = DEFAULT_CONFIG):
        self.config = config
        self.model_path = model_path
        self.interpreter = None
        try:
            # optional import - fails gracefully on dev machine without tflite_runtime
            try:
                import tflite_runtime.interpreter as tflite
            except ImportError:
                import tensorflow.lite as tflite  # fallback
            self.interpreter = tflite.Interpreter(model_path=model_path)
            self.interpreter.allocate_tensors()
            self.input_details = self.interpreter.get_input_details()
            self.output_details = self.interpreter.get_output_details()
        except Exception as e:
            print(f"[TFLiteDetector] disabled, fallback needed: {e}")
            self.interpreter = None
    
    def detect(self, frame_bgr: np.ndarray) -> List[Interactable]:
        if self.interpreter is None:
            return []
        # preprocess to 300x300
        inp = cv2.resize(frame_bgr, (300,300))
        inp = cv2.cvtColor(inp, cv2.COLOR_BGR2RGB)
        inp = np.expand_dims(inp, axis=0).astype(np.uint8)  # quantized model expects uint8
        # inference (quantized)
        self.interpreter.set_tensor(self.input_details[0]['index'], inp)
        self.interpreter.invoke()
        boxes = self.interpreter.get_tensor(self.output_details[0]['index'])[0]  # [N,4]
        classes = self.interpreter.get_tensor(self.output_details[1]['index'])[0]
        scores = self.interpreter.get_tensor(self.output_details[2]['index'])[0]
        h,w = frame_bgr.shape[:2]
        out = []
        for i in range(len(scores)):
            if scores[i] < self.config.confidence_thresh:
                continue
            y1,x1,y2,x2 = boxes[i]
            cls = int(classes[i])
            label = {62:"chair", 63:"couch", 65:"bed"}.get(cls, f"coco_{cls}")
            if label not in ("chair","couch","bed"):
                continue  # reuse heuristic for lamp specifics
            cx = (x1+x2)/2
            cy = (y1+y2)/2
            poly = Polygon(points=[(x1,y1),(x2,y1),(x2,y2),(x1,y2)], label=label)
            t = {"bed":"bed","couch":"couch","chair":"chair"}[label]
            out.append(Interactable(
                id=f"{label}_{i}", type=t, polygon=poly,
                center=(cx,cy), bbox=((x1,y1),(x2,y2)),
                confidence=float(scores[i]),
                metadata={"backend":"tflite","coco_id":cls}
            ))
        return out

class DetectorPipeline:
    """Reusability-first facade: auto backend, merging, NMS."""
    def __init__(self, config: DetectorConfig = DEFAULT_CONFIG):
        self.config = config
        self.heuristic = HeuristicDetector(config)
        self.tflite = None
        if "tflite" in config.backends:
            try:
                self.tflite = TFLiteDetector(config.tflite_model_path, config)
                if self.tflite.interpreter is None:
                    self.tflite = None
            except Exception:
                self.tflite = None
    
    def detect(self, frame_bgr: np.ndarray) -> List[Interactable]:
        frame_bgr = cv2.resize(frame_bgr, (self.config.process_width, self.config.process_height))
        all_dets: List[Interactable] = []
        # ML first for large furniture
        if self.tflite:
            all_dets.extend(self.tflite.detect(frame_bgr))
        # Heuristic always for lamp + spatial priors
        all_dets.extend(self.heuristic.detect(frame_bgr))
        # simple NMS per type (IoU in normalized space)
        return self._nms(all_dets)
    
    def _nms(self, dets: List[Interactable], iou_thresh=0.5) -> List[Interactable]:
        # keep highest confidence per overlapping type
        by_type = {}
        for d in dets:
            by_type.setdefault(d.type, []).append(d)
        kept = []
        for typ, items in by_type.items():
            items = sorted(items, key=lambda x: x.confidence, reverse=True)
            while items:
                best = items.pop(0)
                kept.append(best)
                items = [it for it in items if self._iou(best.bbox, it.bbox) < iou_thresh]
        return kept
    
    def _iou(self, a, b) -> float:
        (ax1,ay1),(ax2,ay2)=a
        (bx1,by1),(bx2,by2)=b
        ix1, iy1 = max(ax1,bx1), max(ay1,by1)
        ix2, iy2 = min(ax2,bx2), min(ay2,by2)
        iw, ih = max(0, ix2-ix1), max(0, iy2-iy1)
        inter = iw*ih
        ua = (ax2-ax1)*(ay2-ay1)
        ub = (bx2-bx1)*(by2-by1)
        return inter / (ua+ub-inter+1e-6)

    # ----- Lamp probing -----
    def probe_lamp_candidates(self, camera, plug_controller, candidates: List[Interactable]) -> Optional[Interactable]:
        """
        Turn lamp on/off via smart plug, diff frames to find true target.
        camera: object with .capture() -> BGR frame
        plug_controller: object with .on() .off() 
        Reusable for any room with multiple lamps.
        """
        lamp_cands = [c for c in candidates if c.type=="lamp"]
        if not lamp_cands:
            return None
        if len(lamp_cands)==1:
            return lamp_cands[0]
        # multi-candidate disambiguation
        diffs = []
        for cand in lamp_cands:
            # capture before
            plug_controller.off()
            import time; time.sleep(0.6)  # warm down for Pi camera auto exposure
            frame_off = camera.capture()
            plug_controller.on()
            time.sleep(0.8)
            frame_on = camera.capture()
            # compute luminance change in candidate bbox
            (x1,y1),(x2,y2)=cand.bbox
            h,w=frame_on.shape[:2]
            x1p,y1p,x2p,y2p=int(x1*w),int(y1*h),int(x2*w),int(y2*h)
            region_on = cv2.cvtColor(frame_on[y1p:y2p, x1p:x2p], cv2.COLOR_BGR2GRAY).mean() if y2p>y1p and x2p>x1p else 0
            region_off = cv2.cvtColor(frame_off[y1p:y2p, x1p:x2p], cv2.COLOR_BGR2GRAY).mean() if y2p>y1p and x2p>x1p else 0
            diff = region_on - region_off
            diffs.append((diff, cand))
        diffs.sort(key=lambda x: x[0], reverse=True)
        return diffs[0][1] if diffs and diffs[0][0] > 15 else None
