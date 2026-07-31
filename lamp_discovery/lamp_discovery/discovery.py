"""
High-level orchestrator — reusable entry point.

Usage:
  discovery = LampDiscovery(detector=..., plug=..., identifier=...)
  result = discovery.discover(frame)  # from numpy image
  result = discovery.discover_from_camera(camera)

Both return DiscoveryResult with target flagged.
"""
from typing import Optional, Callable, List
import numpy as np

from .types import DiscoveryResult
from .detector import LampDetector
from .plug_controller import SmartPlugController
from .identifier import BlinkIdentifier

class LampDiscovery:
    def __init__(self, detector: Optional[LampDetector] = None, plug: Optional[SmartPlugController] = None, identifier: Optional[BlinkIdentifier] = None):
        self.detector = detector or LampDetector(model="auto")
        self.plug = plug
        self.identifier = identifier or BlinkIdentifier()

    def discover(self, frame: np.ndarray, plug: Optional[SmartPlugController] = None, use_blink: bool = True) -> DiscoveryResult:
        """
        frame: BGR uint8 image
        plug: override plug for this call
        use_blink: False to skip blink test (useful for quick preview)
        """
        plug = plug or self.plug
        candidates = self.detector.detect(frame)
        if not candidates or not use_blink or plug is None:
            return DiscoveryResult(all_candidates=candidates, target=candidates[0] if candidates else None, target_index=0 if candidates else -1, confidences=[c.score for c in candidates])

        # build capture_fn that returns current frame snapshot — but we already have one baseline.
        # For true blink we need live captures; here we fake with frame + mock if needed.
        # Caller should use discover_from_camera for real blink.
        # For discover(frame), we simulate toggling using plug + caller must patch capture via closure:
        # So we raise a helpful note: if frame-based, we still run identifier if you supply capture_fn via extra arg below.

        # To keep API simple, if user called discover(frame) with a real plug, we try one-shot identify
        # using the same frame (will low diff but still picks brightest)
        def _cap(): return frame
        target_idx, diffs, debug = self.identifier.identify(candidates, _cap, plug)
        target = candidates[target_idx] if 0 <= target_idx < len(candidates) else None
        return DiscoveryResult(all_candidates=candidates, target=target, target_index=target_idx, confidences=diffs, debug_frames=debug)

    def discover_from_camera(self, camera, plug: Optional[SmartPlugController] = None) -> DiscoveryResult:
        """
        camera: object with capture() -> BGR image, or a callable returning BGR
        """
        plug = plug or self.plug
        if plug is None:
            raise ValueError("No plug controller supplied")

        if callable(camera) and not hasattr(camera, "capture"):
            cap_fn = camera
        else:
            cap_fn = camera.capture

        # first capture for detection
        frame = cap_fn()
        candidates = self.detector.detect(frame)

        if not candidates:
            return DiscoveryResult(all_candidates=[], target=None, target_index=-1, confidences=[])

        target_idx, diffs, debug = self.identifier.identify(candidates, cap_fn, plug)
        target = candidates[target_idx] if 0 <= target_idx < len(candidates) else None
        return DiscoveryResult(all_candidates=candidates, target=target, target_index=target_idx, confidences=diffs, debug_frames=debug)

    # Reusable helper for projector mapping
    def get_animation_target(self, result: DiscoveryResult, prefer: str = "tap") -> Optional[tuple]:
        """
        Return (x,y) in camera image coords for Sprite to run to.
        prefer: "tap"|"center"
        """
        if not result.target:
            return None
        if prefer == "center":
            return result.target.center
        return result.target.tap_point
