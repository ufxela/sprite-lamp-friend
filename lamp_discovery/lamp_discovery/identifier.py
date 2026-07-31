"""
Identifies YOUR lamp by toggling plug and measuring luminance change.
Reusable: no hardcoded camera/plug — uses injected callables.
"""
import time
from typing import Callable, List, Tuple, Optional, Dict, Any
import numpy as np
import cv2

from .types import LampCandidate, BoundingBox
from .plug_controller import SmartPlugController

class BlinkIdentifier:
    def __init__(self, settle_ms: int = 800, diff_threshold: float = 12.0, pad_ratio: float = 0.15, use_lab: bool = True, max_candidates_to_test: int = 6):
        """
        settle_ms: wait after toggle for bulb + auto-exposure
        diff_threshold: LAB L diff to count as "blinked"
        max_candidates_to_test: cap for Pi 3 speed
        """
        self.settle_ms = settle_ms
        self.diff_threshold = diff_threshold
        self.pad_ratio = pad_ratio
        self.use_lab = use_lab
        self.max_candidates = max_candidates_to_test

    def _sleep(self): time.sleep(self.settle_ms/1000.0)

    def _mean_lum(self, frame: np.ndarray, bbox: BoundingBox, img_w: int, img_h: int) -> float:
        p = bbox.padded(img_w, img_h, self.pad_ratio)
        roi = frame[p.y:p.y+p.h, p.x:p.x+p.w]
        if roi.size == 0: return 0.0
        if self.use_lab:
            if len(roi.shape)==3:
                roi_lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB)
                return float(np.mean(roi_lab[:,:,0]))
            return float(np.mean(roi))
        else:
            gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if len(roi.shape)==3 else roi
            return float(np.mean(gray))

    def identify(self,
                 candidates: List[LampCandidate],
                 capture_fn: Callable[[], np.ndarray],
                 plug: SmartPlugController,
                 progress_cb: Optional[Callable[[int, LampCandidate, float], None]] = None
                 ) -> Tuple[int, List[float], Dict[str, Any]]:
        """
        capture_fn: -> BGR np.ndarray (call it after each settle)
        Returns (target_index, diffs, debug)

        Reusable core: capture_fn can be Pi Camera, USB cam, or mock.
        """
        if not candidates:
            return -1, [], {}

        to_test = candidates[:self.max_candidates]
        baseline_frame = capture_fn()
        h,w = baseline_frame.shape[:2]
        diffs=[]
        debug={}

        for idx, cand in enumerate(to_test):
            # baseline luminance
            base_mean = self._mean_lum(baseline_frame, cand.bbox, w, h)

            # OFF
            try:
                plug.turn_off()
            except Exception:
                pass
            self._sleep()
            off_frame = capture_fn()
            off_mean = self._mean_lum(off_frame, cand.bbox, w, h)

            # ON
            try:
                plug.turn_on()
            except Exception:
                pass
            self._sleep()
            on_frame = capture_fn()
            on_mean = self._mean_lum(on_frame, cand.bbox, w, h)

            # diff combines on/off and on/baseline to be robust to auto-exposure drift
            diff = abs(on_mean - off_mean)*0.7 + abs(on_mean - base_mean)*0.3
            # bonus if mean changed more than global mean (reject room-wide daylight change)
            global_off = float(np.mean(cv2.cvtColor(off_frame, cv2.COLOR_BGR2LAB)[:,:,0])) if len(off_frame.shape)==3 else float(np.mean(off_frame))
            global_on = float(np.mean(cv2.cvtColor(on_frame, cv2.COLOR_BGR2LAB)[:,:,0]))
            global_change = abs(global_on - global_off)
            diff_adjusted = diff - global_change*0.2  # penalize whole-room brightness shifts

            diffs.append(float(diff_adjusted))

            if progress_cb:
                progress_cb(idx, cand, float(diff_adjusted))

            # update baseline for next candidate (auto-exposure may have shifted)
            baseline_frame = on_frame

        # choose winner
        if not diffs:
            return -1, [], debug
        best_idx = int(np.argmax(diffs))
        best_diff = diffs[best_idx]
        if best_diff < self.diff_threshold:
            # No candidate clearly blinked
            return -1, diffs, debug
        return best_idx, diffs, debug
