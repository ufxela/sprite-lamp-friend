"""
Reusable room understanding module for Pi 3 + Pi Camera Module v2

Designed for: 11x11 room, projector+camera opposite lamp wall, cheap Amazon projector.
Sprite can run on ground/desks, sit on bed/couch/bedstand, avoid obstacles.

Reusability: backends swappable, no hardcoded pixels, works without ML, upgrade path to TFLite.
"""
from .config import DetectorConfig, DEFAULT_CONFIG, WALKABLE_TYPES, SITTABLE_TYPES
from .models import (
    Polygon, Surface, Obstacle, Interactable,
    ProjectorCalibration, RoomModel,
)
from .detector import HeuristicDetector, TFLiteDetector, DetectorPipeline
from .room_model import SurfaceExtractor, CalibrationHelper
from .api import RoomUnderstandingAPI

__all__ = [
    "RoomUnderstandingAPI",
    "RoomModel",
    "Surface",
    "Interactable",
    "Obstacle",
    "Polygon",
    "ProjectorCalibration",
    "DetectorPipeline",
    "HeuristicDetector",
    "TFLiteDetector",
    "SurfaceExtractor",
    "CalibrationHelper",
    "DetectorConfig",
    "DEFAULT_CONFIG",
    "WALKABLE_TYPES",
    "SITTABLE_TYPES",
]

def create_room_api(room_width_ft: float = 11, room_depth_ft: float = 11, tflite_path: str = None) -> RoomUnderstandingAPI:
    """Factory - one-liner for Pi boot script"""
    cfg = DetectorConfig(room_width_ft=room_width_ft, room_depth_ft=room_depth_ft)
    if tflite_path:
        cfg.tflite_model_path = tflite_path
    return RoomUnderstandingAPI(cfg)
