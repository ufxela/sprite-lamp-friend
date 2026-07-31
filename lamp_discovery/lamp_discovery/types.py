"""
Reusable types for lamp discovery.
"""
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple, Dict, Any

@dataclass
class BoundingBox:
    x: int
    y: int
    w: int
    h: int
    def to_xyxy(self) -> Tuple[int,int,int,int]:
        return (self.x, self.y, self.x+self.w, self.y+self.h)
    def center(self) -> Tuple[int,int]:
        return (self.x + self.w//2, self.y + self.h//2)
    def area(self) -> int:
        return self.w * self.h
    def padded(self, img_w: int, img_h: int, pad_ratio: float = 0.15) -> 'BoundingBox':
        px = int(self.w * pad_ratio)
        py = int(self.h * pad_ratio)
        x0 = max(0, self.x - px)
        y0 = max(0, self.y - py)
        x1 = min(img_w, self.x + self.w + px)
        y1 = min(img_h, self.y + self.h + py)
        return BoundingBox(x0, y0, x1-x0, y1-y0)

@dataclass
class LampCandidate:
    bbox: BoundingBox
    score: float = 1.0
    mean_luminance: float = 0.0
    center: Tuple[int,int] = field(default_factory=lambda: (0,0))
    tap_point: Tuple[int,int] = field(default_factory=lambda: (0,0))  # where Sprite should run to
    label: str = "lamp"
    source: str = "heuristic"  # yolo|ssd|heuristic

    def to_dict(self) -> dict:
        d = asdict(self)
        d['bbox'] = asdict(self.bbox)
        return d

@dataclass
class DiscoveryResult:
    all_candidates: List[LampCandidate]
    target: Optional[LampCandidate] = None
    target_index: int = -1
    confidences: List[float] = field(default_factory=list)  # blink diff per candidate
    debug_frames: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, include_debug=False) -> dict:
        return {
            "all_candidates": [c.to_dict() for c in self.all_candidates],
            "target": self.target.to_dict() if self.target else None,
            "target_index": self.target_index,
            "confidences": self.confidences,
        }
