"""
surfaces.py + room_model.py - converts detections into navigable surfaces

Handles:
- Wall plane estimation (largest planar area opposite camera)
- Floor plane (bottom trapezoid)
- Walkable: floor, desk/table tops (if high confidence), avoid bed bulk
- Sittable: bed top, couch seat
- Obstacles: bed feet, bedstand edges

Pi-optimized: no RANSAC on dense pointclouds, uses 2D image cues + priors.
"""
from typing import List, Tuple, Optional
import numpy as np
import cv2
from .models import Surface, Polygon, Interactable, RoomModel, ProjectorCalibration, Obstacle
from .config import DetectorConfig, DEFAULT_CONFIG, WALKABLE_TYPES, SITTABLE_TYPES

class SurfaceExtractor:
    def __init__(self, config: DetectorConfig = DEFAULT_CONFIG):
        self.config = config
    
    def extract(self, frame_bgr: np.ndarray, interactables: List[Interactable], calibration: Optional[ProjectorCalibration]=None) -> RoomModel:
        h,w = frame_bgr.shape[:2]
        model = RoomModel(width_ft=self.config.room_width_ft, depth_ft=self.config.room_depth_ft)
        
        # 1. Wall plane - top ~62% is wall opposite camera in described setup
        wall_y_top = 0.05
        wall_y_bottom = 0.62
        wall_poly = Polygon(points=[
            (0.02, wall_y_top),
            (0.98, wall_y_top),
            (0.98, wall_y_bottom),
            (0.02, wall_y_bottom)
        ], label="main_wall")
        model.wall_plane = wall_poly
        
        # projectible area = wall minus calibration clipping
        if calibration and calibration.usable_polygon:
            proj_poly = calibration.usable_polygon
        else:
            proj_poly = wall_poly
        
        model.calibration = calibration or ProjectorCalibration(
            usable_polygon=proj_poly,
            confidence=0.4
        )
        
        # 2. Floor plane - bottom trapezoid (perspective)
        floor_poly = Polygon(points=[
            (0.05, wall_y_bottom+0.02),
            (0.95, wall_y_bottom+0.02),
            (0.98, 0.96),
            (0.02, 0.96)
        ], label="floor")
        model.floor_plane = floor_poly
        
        # floor surface - walkable
        floor_surf = Surface(
            id="floor_main", type="floor", polygon=floor_poly,
            is_walkable=True, is_sittable=False, height_m=0.0,
            metadata={"ft_width": 11, "ft_depth": 11}
        )
        model.surfaces.append(floor_surf)
        
        # 3. Wall as projectable surface
        wall_surf = Surface(
            id="wall_main", type="projectable_wall", polygon=wall_poly,
            is_walkable=False, is_sittable=False, height_m=1.5,
            metadata={"projectable": True, "material": "wall"}
        )
        model.surfaces.append(wall_surf)
        
        # 4. Convert interactables -> surfaces/obstacles/sittable
        for it in interactables:
            # type mapping
            if it.type == "bed":
                bed_poly = it.polygon
                # bed top is sittable, but bulk is obstacle for floor walking
                bed_surf = Surface(
                    id=f"surface_{it.id}", type="bed", polygon=bed_poly,
                    is_walkable=False, is_sittable=True, height_m=self.config.height_map.get("bed",0.45),
                    metadata={"source": it.id, "side": "left", "confidence": it.confidence}
                )
                model.surfaces.append(bed_surf)
                # floor obstacle for feet
                bed_obs = Obstacle(
                    id=f"obs_{it.id}", label="bed_frame",
                    polygon=bed_poly, blocks_walk=True, blocks_projection=False
                )
                model.obstacles.append(bed_obs)
            
            elif it.type == "couch":
                couch_surf = Surface(
                    id=f"surface_{it.id}", type="couch", polygon=it.polygon,
                    is_walkable=False, is_sittable=True, height_m=self.config.height_map.get("couch",0.35),
                    metadata={"side":"right"}
                )
                model.surfaces.append(couch_surf)
                model.obstacles.append(Obstacle(id=f"obs_{it.id}", label="couch", polygon=it.polygon, blocks_walk=True))
            
            elif it.type == "bedstand":
                # small walkable top for Sprite to jump onto, but not floor walk
                bs_surf = Surface(
                    id=f"surface_{it.id}", type="bedstand", polygon=it.polygon,
                    is_walkable=True, is_sittable=True,
                    height_m=self.config.height_map.get("bedstand",0.6),
                    metadata={"is_jump_target": True, "parent_lamp": it.metadata.get("parent_lamp")}
                )
                model.surfaces.append(bs_surf)
                # not blocking walk heavily
                model.obstacles.append(Obstacle(id=f"obs_{it.id}", label="bedstand", polygon=it.polygon, blocks_walk=False, blocks_projection=False))
            
            elif it.type == "chair":
                model.surfaces.append(Surface(
                    id=f"surface_{it.id}", type="chair", polygon=it.polygon,
                    is_walkable=False, is_sittable=True, height_m=0.4,
                    metadata={}
                ))
        
        # store interactables
        model.interactables = interactables
        
        return model

class CalibrationHelper:
    """Projector-camera feedback for mapping - Pi Camera v2 specific"""
    def __init__(self, config: DetectorConfig = DEFAULT_CONFIG):
        self.config = config
    
    def estimate_projector_area(self, camera_capture_func, projector_display_func) -> ProjectorCalibration:
        """
        Reusable calibration: display white, gray codes, detect usable quad
        camera_capture_func: ()->BGR frame
        projector_display_func: (image)->None (shows on projector)
        
        Lightweight enough for Pi 3: just 4-point homography, not full structured light.
        Upgradeable to Gray code later (interface stable)
        """
        h,w = self.config.process_height, self.config.process_width
        
        # 1. Show all-white to find max illuminated quad
        white = np.ones((1080,1920,3), dtype=np.uint8)*255
        projector_display_func(white)
        import time; time.sleep(0.5)
        frame = camera_capture_func()
        if frame is None:
            # fallback no camera
            return ProjectorCalibration(
                usable_polygon=Polygon(points=[(0.1,0.1),(0.9,0.1),(0.9,0.6),(0.1,0.6)], label="fallback"),
                confidence=0.2
            )
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        _, thr = cv2.threshold(gray, 60, 255, cv2.THRESH_BINARY)
        contours, _ = cv2.findContours(thr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return ProjectorCalibration(
                usable_polygon=Polygon(points=[(0.05,0.05),(0.95,0.05),(0.95,0.62),(0.05,0.62)], label="wall_estimate"),
                confidence=0.3
            )
        largest = max(contours, key=cv2.contourArea)
        # approx quad
        epsilon = 0.02*cv2.arcLength(largest, True)
        approx = cv2.approxPolyDP(largest, epsilon, True)
        if len(approx) >=4:
            pts = approx.reshape(-1,2)
            # convert to normalized 0-1
            norm_pts = [(float(x)/frame.shape[1], float(y)/frame.shape[0]) for x,y in pts[:4]]
            # order clockwise tl,tr,br,bl
            norm_pts = self._order_clockwise(norm_pts)
        else:
            x,y,wc,hc = cv2.boundingRect(largest)
            norm_pts = [
                (x/frame.shape[1], y/frame.shape[0]),
                ((x+wc)/frame.shape[1], y/frame.shape[0]),
                ((x+wc)/frame.shape[1], (y+hc)/frame.shape[0]),
                (x/frame.shape[1], (y+hc)/frame.shape[0])
            ]
        
        # homography - identity placeholder for now, upgrade later
        # For cheap Amazon projector not square, this quad IS keystone correction
        usable = Polygon(points=norm_pts[:4], label="projector_usable")
        
        # Estimate tilt from quad shape
        # if top width < bottom width, projector is low
        top_w = abs(norm_pts[1][0]-norm_pts[0][0])
        bot_w = abs(norm_pts[2][0]-norm_pts[3][0])
        tilt_y = (bot_w - top_w) / max(top_w,0.01)
        
        return ProjectorCalibration(
            usable_polygon=usable,
            keystone_correction={"tilt_y": float(tilt_y), "tilt_x": 0.0, "top_w": float(top_w), "bot_w": float(bot_w)},
            confidence=0.75 if len(approx)>=4 else 0.5
        )
    
    def _order_clockwise(self, pts):
        # sort by angle around centroid
        import math
        cx = sum(p[0] for p in pts)/len(pts)
        cy = sum(p[1] for p in pts)/len(pts)
        def angle(p): return math.atan2(p[1]-cy, p[0]-cx)
        return sorted(pts, key=angle)
