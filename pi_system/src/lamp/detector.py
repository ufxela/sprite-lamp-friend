"""
Lamp auto-discovery

Problem: multiple lamps in camera view, need to find target lamp on bedstand

Method:
  1. CV lamp candidates: bright blob + lamp shape (circular/vertical)
  2. Blink test: for n cycles, turn smart plug OFF/ON, capture diff, see which candidate illuminates
  3. Output precise (x,y) in camera + projector coords

Pi 3 friendly: uses simple luminance diff, not neural net
"""
import cv2, numpy as np, time
from typing import List, Tuple

class LampDetector:
    def __init__(self, camera, plug, calibrator=None, diff_thresh=25):
        self.cam = camera
        self.plug = plug
        self.calib = calibrator
        self.thresh = diff_thresh

    def find_lamp_candidates(self, frame=None) -> List[dict]:
        if frame is None:
            frame = self.cam.capture()
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        # bright regions = lamp candidates
        _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cands = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if 100 < area < 10000:
                x,y,w,h = cv2.boundingRect(cnt)
                aspect = h/w if w else 0
                # lamp on bedstand ~ in center band
                cx = x+w//2; cy = y+h//2
                cands.append({"bbox":[x,y,w,h], "center":[cx,cy], "area":area, "aspect":aspect})
        # sort by brightness / centeredness heuristic
        # center x ~ 0.5 (bedstand), not left bed, not right couch
        def score(c):
            cx = c["center"][0] / frame.shape[1]
            center_score = 1-abs(cx-0.5)*2
            return c["area"]*0.001 + center_score
        cands.sort(key=score, reverse=True)
        return cands[:5]

    def blink_test(self, cycles=3) -> Tuple[int, float]:
        """
        Turns plug off/on and measures which region changes most.
        Returns index of candidate + confidence
        """
        candidates = self.find_lamp_candidates()
        if not candidates:
            print("[Lamp] No candidates, will use room center")
            return None, 0

        scores = [0]*len(candidates)
        import asyncio

        for i in range(cycles):
            # off
            try:
                self.plug.turn_off_sync()
            except Exception as e:
                print(f"[Lamp] plug off err {e}")
            time.sleep(1.2)
            off = self.cam.capture()
            off_g = cv2.cvtColor(off, cv2.COLOR_BGR2GRAY)

            # on
            try:
                self.plug.turn_on_sync()
            except Exception as e:
                print(f"[Lamp] plug on err {e}")
            time.sleep(1.2)
            on = self.cam.capture()
            on_g = cv2.cvtColor(on, cv2.COLOR_BGR2GRAY)

            diff = cv2.absdiff(on_g, off_g)
            # for each candidate, sum diff
            for idx,c in enumerate(candidates):
                x,y,w,h = c["bbox"]
                roi = diff[y:y+h, x:x+w]
                if roi.size==0: continue
                mean_diff = np.mean(roi)
                scores[idx]+=mean_diff
        best = int(np.argmax(scores))
        conf = float(scores[best]/cycles/255) if cycles else 0
        print(f"[Lamp] blink scores {scores} -> best {best} conf {conf:.2f}")
        return best, conf

    def locate(self):
        cands = self.find_lamp_candidates()
        best_idx, conf = self.blink_test()
        if best_idx is None:
            # fallback: room center
            frame = self.cam.capture()
            h,w = frame.shape[:2]
            center = [w//2, int(h*0.5)]
            proj_pt = self._to_proj(center) if self.calib else center
            return {"camera":center, "projector":proj_pt, "confidence":0.3, "method":"fallback_center"}

        cand = cands[best_idx]
        cam_pt = cand["center"]
        proj_pt = self._to_proj(cam_pt) if self.calib else cam_pt
        return {"camera":cam_pt, "projector":proj_pt, "confidence":conf, "candidate":cand, "candidates":cands, "method":"blink"}

    def _to_proj(self, pt):
        if not self.calib: return pt
        try:
            H,_ = self.calib.load()
            if H is None: return pt
            p = np.array(pt, dtype=np.float32).reshape(-1,1,2)
            res = cv2.perspectiveTransform(p, H)
            return res.reshape(-1,2)[0].tolist()
        except:
            return pt
