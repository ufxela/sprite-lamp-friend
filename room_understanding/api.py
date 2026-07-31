"""
api.py - the public reusable interface for Sprite animation

Usage:

    from room_understanding import RoomUnderstandingAPI
    api = RoomUnderstandingAPI()
    frame = camera.capture()  # BGR numpy
    model = api.update(frame)
    
    api.is_walkable((0.5,0.8)) # True/False
    api.get_surfaces()
    api.get_interactables()
    api.get_lamp()
    api.get_projectable_area()
    api.navmesh() # grid for A* pathing

Designed so animation code never imports cv2 directly.
"""
from typing import List, Tuple, Optional, Dict
import numpy as np
from .models import RoomModel, Surface, Interactable, Obstacle, Polygon
from .config import DetectorConfig, DEFAULT_CONFIG
from .detector import DetectorPipeline
from .room_model import SurfaceExtractor, CalibrationHelper

Vec2 = Tuple[float, float]

class RoomUnderstandingAPI:
    def __init__(self, config: DetectorConfig = DEFAULT_CONFIG):
        self.config = config
        self.detector = DetectorPipeline(config)
        self.extractor = SurfaceExtractor(config)
        self.calibrator = CalibrationHelper(config)
        self._model: Optional[RoomModel] = None
        self._last_frame: Optional[np.ndarray] = None
        self._calibrated: bool = False
    
    # ---- Core update ----
    def update(self, frame_bgr: np.ndarray) -> RoomModel:
        """Main entry - call per frame or on demand (cheap enough for Pi 3 @ 2-3 fps)"""
        self._last_frame = frame_bgr
        interactables = self.detector.detect(frame_bgr)
        
        # use existing calibration if done, else estimate from frame alone
        calib = self._model.calibration if self._model and self._model.calibration else None
        self._model = self.extractor.extract(frame_bgr, interactables, calib)
        return self._model
    
    def calibrate_projector(self, camera_capture_func, projector_display_func) -> RoomModel:
        """Call once at setup - does projector-camera feedback loop"""
        calib = self.calibrator.estimate_projector_area(camera_capture_func, projector_display_func)
        if self._model:
            self._model.calibration = calib
        else:
            # create minimal model
            from .models import RoomModel
            self._model = RoomModel(calibration=calib)
        self._calibrated = True
        return self._model
    
    # ---- Bounds API (for animation) ----
    def is_walkable(self, pt: Vec2) -> bool:
        if not self._model:
            return False
        x,y = pt
        # must be inside projectable/floor? floor mainly
        for surf in self._model.get_walkable_surfaces():
            if surf.contains(pt):
                # check not blocked by obstacle interior
                for obs in self._model.obstacles:
                    if obs.blocks_walk and obs.polygon.points and self._point_in_poly(pt, obs.polygon.points):
                        # allow bedstand tops to be walkable even if obstacle flagged
                        if "bedstand" not in surf.type:
                            # still blocked unless surf is bedstand itself
                            if not any(s.id.endswith(obs.id.replace("obs_","")) for s in [surf]):
                                # more lenient: obstacle only blocks floor, not elevated surfaces
                                if surf.type == "floor":
                                    return False
                return True
        return False
    
    def is_sittable(self, pt: Vec2) -> Optional[Surface]:
        if not self._model:
            return None
        for surf in self._model.get_sittable_surfaces():
            if surf.contains(pt):
                return surf
        return None
    
    def get_surfaces(self) -> List[Surface]:
        return self._model.surfaces if self._model else []
    
    def get_obstacles(self) -> List[Obstacle]:
        return self._model.obstacles if self._model else []
    
    def get_interactables(self) -> List[Interactable]:
        return self._model.interactables if self._model else []
    
    def get_lamp_targets(self) -> List[Interactable]:
        return [i for i in self.get_interactables() if i.type=="lamp"]
    
    def get_lamp(self) -> Optional[Interactable]:
        """primary lamp - highest confidence or probed"""
        lamps = self.get_lamp_targets()
        if not lamps:
            return None
        return sorted(lamps, key=lambda x: x.confidence, reverse=True)[0]
    
    def get_projectable_area(self) -> Optional[Polygon]:
        if not self._model:
            return None
        return self._model.get_projectable()
    
    def get_bedstand(self) -> Optional[Interactable]:
        bss = [i for i in self.get_interactables() if i.type=="bedstand"]
        return bss[0] if bss else None
    
    # ---- Navigation helpers for Sprite ----
    def navmesh(self, grid_res: int = 40) -> np.ndarray:
        """
        Returns binary grid [grid_res x grid_res] True=walkable
        40x40 = 1600 cells, ~0.1ms on Pi 3, good for A*
        Animation code can A* over this.
        """
        grid = np.zeros((grid_res, grid_res), dtype=np.bool_)
        for gy in range(grid_res):
            for gx in range(grid_res):
                pt = ((gx+0.5)/grid_res, (gy+0.5)/grid_res)
                grid[gy,gx] = self.is_walkable(pt)
        return grid
    
    def find_path(self, start: Vec2, end: Vec2) -> List[Vec2]:
        """Simple A* over navmesh, returns list of waypoints in normalized coords"""
        grid_res = 50
        grid = self.navmesh(grid_res)
        # convert start/end to grid
        sx, sy = int(start[0]*grid_res), int(start[1]*grid_res)
        ex, ey = int(end[0]*grid_res), int(end[1]*grid_res)
        sx = max(0,min(grid_res-1,sx)); sy = max(0,min(grid_res-1,sy))
        ex = max(0,min(grid_res-1,ex)); ey = max(0,min(grid_res-1,ey))
        if not grid[sy,sx] or not grid[ey,ex]:
            # if start/end not walkable, snap to nearest walkable
            sx,sy = self._nearest_walkable(grid, sx,sy)
            ex,ey = self._nearest_walkable(grid, ex,ey)
        # A*
        import heapq
        open_set=[(0,sx,sy)]
        came_from: Dict[Tuple[int,int], Tuple[int,int]] = {}
        g = {(sx,sy):0}
        while open_set:
            _,cx,cy = heapq.heappop(open_set)
            if (cx,cy)==(ex,ey):
                # reconstruct
                path=[(ex/grid_res, ey/grid_res)]
                cur=(cx,cy)
                while cur in came_from:
                    cur=came_from[cur]
                    path.append((cur[0]/grid_res, cur[1]/grid_res))
                path.reverse()
                return path
            for dx,dy in [(1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)]:
                nx,ny=cx+dx,cy+dy
                if 0<=nx<grid_res and 0<=ny<grid_res and grid[ny,nx]:
                    ng = g[(cx,cy)] + (1.4 if dx!=0 and dy!=0 else 1.0)
                    if (nx,ny) not in g or ng < g[(nx,ny)]:
                        g[(nx,ny)]=ng
                        h = abs(nx-ex)+abs(ny-ey)
                        heapq.heappush(open_set,(ng+h,nx,ny))
                        came_from[(nx,ny)]=(cx,cy)
        # fallback straight line
        return [start, end]
    
    def to_projector_coords(self, pt: Vec2) -> Vec2:
        """Convert camera normalized -> projector normalized using homography if calibrated"""
        if not self._model or not self._model.calibration or self._model.calibration.homography_camera_to_proj is None:
            return pt  # assume 1:1 for uncalibrated (wall estimate)
        H = self._model.calibration.homography_camera_to_proj
        x,y = pt
        p = H @ np.array([x,y,1.0])
        if abs(p[2])<1e-6:
            return pt
        return (float(p[0]/p[2]), float(p[1]/p[2]))
    
    def _nearest_walkable(self, grid: np.ndarray, gx: int, gy: int, radius=10):
        # spiral search
        for r in range(1, radius+1):
            for dx in range(-r,r+1):
                for dy in range(-r,r+1):
                    nx,ny=gx+dx,gy+dy
                    if 0<=nx<grid.shape[1] and 0<=ny<grid.shape[0] and grid[ny,nx]:
                        return nx,ny
        return gx,gy
    
    def _point_in_poly(self, pt: Vec2, poly: List[Vec2]) -> bool:
        x,y=pt
        inside=False
        if len(poly)<3:
            return False
        p1x,p1y=poly[0]
        for i in range(len(poly)+1):
            p2x,p2y=poly[i%len(poly)]
            if y>min(p1y,p2y):
                if y<=max(p1y,p2y):
                    if x<=max(p1x,p2x):
                        if p1y!=p2y:
                            xinters=(y-p1y)*(p2x-p1x)/(p2y-p1y)+p1x
                        if p1x==p2x or x<=xinters:
                            inside=not inside
            p1x,p1y=p2x,p2y
        return inside
