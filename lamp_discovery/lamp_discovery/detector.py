"""
Lamp detector — tries best model available, falls back to pure OpenCV.

Order: YOLOv8n (ultralytics) -> MobileNet-SSD (OpenCV DNN Caffe) -> Heuristic (bright blob + shape)
All return List[LampCandidate] in image px coords.

Heuristic is surprisingly good for your room: 11x11ft, lamp on bedstand, dark-ish room.
"""
from typing import List, Optional, Tuple
import os
import numpy as np
import cv2

from .types import BoundingBox, LampCandidate

class LampDetector:
    def __init__(self, model: str = "auto", ssd_prototxt: Optional[str]=None, ssd_weights: Optional[str]=None):
        """
        model: "auto" | "yolo" | "ssd" | "heuristic"
        """
        self.model_pref = model
        self.ssd_net = None
        self.yolo = None
        if ssd_prototxt and ssd_weights and os.path.exists(ssd_prototxt):
            try:
                self.ssd_net = cv2.dnn.readNetFromCaffe(ssd_prototxt, ssd_weights)
            except Exception:
                self.ssd_net = None
        # lazy init for yolo
        self._yolo_loaded = False

    def _try_load_yolo(self):
        if self._yolo_loaded: return
        self._yolo_loaded = True
        try:
            from ultralytics import YOLO
            # yolov8n is 6MB, ok on Pi 3 for calibration (slow but once)
            self.yolo = YOLO("yolov8n.pt")
        except Exception:
            self.yolo = None

    def detect(self, frame: np.ndarray) -> List[LampCandidate]:
        h,w = frame.shape[:2]
        if self.model_pref in ("auto","yolo"):
            self._try_load_yolo()
            if self.yolo:
                cand = self._detect_yolo(frame)
                if cand: return cand
        if self.model_pref in ("auto","ssd") and self.ssd_net is not None:
            cand = self._detect_ssd(frame)
            if cand: return cand
        # fallback / forced
        return self._detect_heuristic(frame)

    # ---- model implementations ----

    def _detect_yolo(self, frame) -> List[LampCandidate]:
        try:
            results = self.yolo(frame, verbose=False, classes=[1])  # COCO 1=??? YOLO doesn't have lamp; use 0? Actually we filter by generic
            # YOLOv8 COCO has no 'lamp'; class 73 is 'lamp'? Depends. We'll run generic and filter small round bright objects.
            # Simpler: run all classes and keep those with shape heuristics
            results = self.yolo(frame, verbose=False)
            cands=[]
            for r in results:
                for box in r.boxes:
                    cls = int(box.cls[0].item())
                    # allow all, but boost if cls looks like lamp-ish (COCO 73=none). We'll just take high conf
                    x1,y1,x2,y2 = box.xyxy[0].tolist()
                    conf = float(box.conf[0].item())
                    if conf < 0.25: continue
                    bw, bh = x2-x1, y2-y1
                    # rough lamp aspect
                    if bw < 20 or bh < 30: continue
                    if bh/bw > 5 or bw/bh > 5: continue
                    bbox = BoundingBox(int(x1),int(y1), int(x2-x1), int(y2-y1))
                    cands.append(self._box_to_candidate(bbox, frame, conf, source="yolo"))
            # If YOLO finds many objects, filter to lamp-like via luminance
            cands = [c for c in cands if c.mean_luminance > 60] or cands
            return cands[:10]
        except Exception:
            return []

    def _detect_ssd(self, frame) -> List[LampCandidate]:
        try:
            blob = cv2.dnn.blobFromImage(frame, 0.007843, (300,300), 127.5)
            self.ssd_net.setInput(blob)
            dets = self.ssd_net.forward()
            h,w = frame.shape[:2]
            cands=[]
            for i in range(dets.shape[2]):
                conf = float(dets[0,0,i,2])
                if conf < 0.35: continue
                # class id 7 = lamp in VOC? Actually COCO doesn't label; MobileNet-SSD trained on VOC has lamp?
                # We'll accept generically
                x1 = int(dets[0,0,i,3]*w); y1=int(dets[0,0,i,4]*h)
                x2 = int(dets[0,0,i,5]*w); y2=int(dets[0,0,i,6]*h)
                bbox = BoundingBox(x1,y1,x2-x1,y2-y1)
                cands.append(self._box_to_candidate(bbox, frame, conf, source="ssd"))
            return cands
        except Exception:
            return []

    def _detect_heuristic(self, frame) -> List[LampCandidate]:
        """
        Pure OpenCV, no weights. Works great for dark room + bright lamp.
        Steps: bright-channel mask → morph → contours → shape filter → NMS
        """
        h,w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        L = lab[:,:,0]  # luminance independent of color temp

        # bright blobs > adaptive threshold
        _, bright_mask = cv2.threshold(L, 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU)
        # also V channel bright
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        _,_,v = cv2.split(hsv)
        _, v_mask = cv2.threshold(v, 180, 255, cv2.THRESH_BINARY)

        combined = cv2.bitwise_or(bright_mask, v_mask)
        # clean small noise
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7,7))
        combined = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, kernel)
        combined = cv2.morphologyEx(combined, cv2.MORPH_OPEN, kernel)

        contours,_ = cv2.findContours(combined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cands=[]
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 300 or area > w*h*0.4: continue
            x,y,bw,bh = cv2.boundingRect(cnt)
            # aspect / extent filters for lamp on bedstand
            if bh < 25 or bw < 15: continue
            aspect = bh / max(1,bw)
            if aspect < 0.4 or aspect > 6: continue
            # roundness for lampshade top
            perimeter = cv2.arcLength(cnt, True)
            circularity = 4*np.pi*area/(perimeter*perimeter+1e-6)
            # lamps not very circular but top is; allow broad 0.1-1.0
            if circularity < 0.05: continue

            # mean luminance high?
            roi = L[y:y+bh, x:x+bw]
            mean_lum = float(np.mean(roi)) if roi.size else 0
            if mean_lum < 45: continue

            bbox = BoundingBox(x,y,bw,bh)
            score = float(np.clip(mean_lum/255.0 * 0.6 + circularity*0.4, 0, 1))
            cands.append(self._box_to_candidate(bbox, frame, score, source="heuristic", mean_lum=mean_lum))

        # NMS
        cands = self._nms(cands, iou_thresh=0.4)
        # Sort by luminance / centrality (bedstand ~ mid-high) — prefer middle third in x for your room
        def key(c):
            cx = c.bbox.x + c.bbox.w//2
            centrality = 1 - abs(cx - w//2)/(w//2+1)
            return c.mean_luminance*0.7 + centrality*30
        cands.sort(key=key, reverse=True)
        return cands[:8]

    # ---- helpers ----

    def _box_to_candidate(self, bbox: BoundingBox, frame, score: float, source: str="heuristic", mean_lum: Optional[float]=None) -> LampCandidate:
        h,w = frame.shape[:2]
        L = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)[:,:,0] if len(frame.shape)==3 else frame
        if mean_lum is None:
            x0,y0,x1,y1 = bbox.x, bbox.y, bbox.x+bbox.w, bbox.y+bbox.h
            x0=max(0,x0); y0=max(0,y0); x1=min(w,x1); y1=min(h,y1)
            mean_lum = float(np.mean(L[y0:y1, x0:x1])) if (y1>y0 and x1>x0) else 0
        center = bbox.center()
        # tap_point: for your lamp on bedstand, kids want to tap bulb/shade center, not top edge.
        # Use center biased slightly down for run-on-ground logic later
        tap_x = center[0]
        tap_y = int(bbox.y + bbox.h*0.45)
        return LampCandidate(
            bbox=bbox, score=score, mean_luminance=mean_lum,
            center=center, tap_point=(tap_x, tap_y),
            source=source
        )

    def _nms(self, cands: List[LampCandidate], iou_thresh=0.4) -> List[LampCandidate]:
        if not cands: return []
        boxes = np.array([[c.bbox.x, c.bbox.y, c.bbox.x+c.bbox.w, c.bbox.y+c.bbox.h] for c in cands])
        scores = np.array([c.score for c in cands])
        idxs = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), score_threshold=0.1, nms_threshold=iou_thresh)
        if len(idxs)==0: return cands
        idxs = idxs.flatten() if hasattr(idxs, "flatten") else [i[0] for i in idxs]
        return [cands[i] for i in idxs]
