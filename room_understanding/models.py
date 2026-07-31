"""
Data models for room understanding - reusable, framework-agnostic
"""
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Optional, Literal
import numpy as np

Vec2 = Tuple[float, float]  # normalized 0-1 coords
Vec3 = Tuple[float, float, float]

SurfaceType = Literal["floor", "wall", "desk", "table", "bedstand", "shelf", "projectable_wall"]
SittableType = Literal["bed", "couch", "chair", "bedstand"]
InteractableType = Literal["lamp", "bedstand", "bed", "couch", "desk", "chair", "switch"]

@dataclass
class Polygon:
    """Normalized polygon 0-1 space, converts to pixel space on demand"""
    points: List[Vec2]  # clockwise
    label: str = ""
    
    def to_pixel(self, width: int, height: int) -> List[Tuple[int,int]]:
        return [(int(x*width), int(y*height)) for x,y in self.points]
    
    def to_array(self) -> np.ndarray:
        return np.array(self.points, dtype=np.float32)

@dataclass
class Surface:
    id: str
    type: SurfaceType
    polygon: Polygon
    is_walkable: bool
    is_sittable: bool
    height_m: float  # estimated relative height 0= floor, 1= ceiling
    normal: Optional[Vec3] = None
    metadata: Dict = field(default_factory=dict)
    
    def contains(self, pt: Vec2) -> bool:
        """point-in-poly using winding, lightweight no cv2 dependency for logic"""
        x, y = pt
        poly = self.polygon.points
        n = len(poly)
        inside = False
        p1x, p1y = poly[0]
        for i in range(n+1):
            p2x, p2y = poly[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (y-p1y)*(p2x-p1x)/(p2y-p1y)+p1x
                        if p1x == p2x or x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y
        return inside

@dataclass
class Obstacle:
    id: str
    label: str
    polygon: Polygon
    blocks_walk: bool = True
    blocks_projection: bool = False

@dataclass
class Interactable:
    id: str
    type: InteractableType
    polygon: Polygon
    center: Vec2
    bbox: Tuple[Vec2, Vec2]  # (min, max) normalized
    confidence: float = 1.0
    is_lamp_target_candidate: bool = False
    metadata: Dict = field(default_factory=dict)

@dataclass
class ProjectorCalibration:
    """Result of projector-camera feedback loop"""
    usable_polygon: Polygon  # where projector can draw without clipping
    homography_camera_to_proj: Optional[np.ndarray] = None  # 3x3 matrix
    homography_proj_to_camera: Optional[np.ndarray] = None
    keystone_correction: Dict = field(default_factory=dict)  # {tilt_x, tilt_y, scale}
    resolution: Tuple[int,int] = (1920,1080)
    confidence: float = 0.0

@dataclass
class RoomModel:
    width_ft: float = 11.0
    depth_ft: float = 11.0
    surfaces: List[Surface] = field(default_factory=list)
    obstacles: List[Obstacle] = field(default_factory=list)
    interactables: List[Interactable] = field(default_factory=list)
    calibration: Optional[ProjectorCalibration] = None
    wall_plane: Optional[Polygon] = None
    floor_plane: Optional[Polygon] = None
    
    # Helper getters for reusability
    def get_walkable_surfaces(self) -> List[Surface]:
        return [s for s in self.surfaces if s.is_walkable]
    
    def get_sittable_surfaces(self) -> List[Surface]:
        return [s for s in self.surfaces if s.is_sittable]
    
    def get_projectable(self) -> Optional[Polygon]:
        if self.calibration:
            return self.calibration.usable_polygon
        return self.wall_plane
