"""
config.py - tunable for Pi 3 and reusability across rooms
All values in normalized or physical terms, not hardcoded pixels.
"""
from dataclasses import dataclass

@dataclass
class DetectorConfig:
    # Downscale for Pi 3 performance - Pi Camera v2 is 3280x2464 but we process at 640x480
    process_width: int = 640
    process_height: int = 480
    
    # Object detection backend: 'tflite' (MobileNet SSD), 'opencv_haar', 'heuristic'
    # Auto-fallback order for Pi 3: try tflite -> opencv -> heuristic
    backends: tuple = ("tflite", "opencv", "heuristic")
    tflite_model_path: str = "models/mobilenet_ssd_v2_coco_quant.tflite"  # 4MB, Pi-friendly
    confidence_thresh: float = 0.4
    
    # Color ranges for heuristic lamp detection (warm light)
    lamp_hsv_warm_low: tuple = (15, 80, 180)
    lamp_hsv_warm_high: tuple = (35, 255, 255)
    
    # Room priors - 11x11 setup but overridable
    room_width_ft: float = 11.0
    room_depth_ft: float = 11.0
    
    # Surface heights relative (0 floor, 0.3 couch seat, 0.4 bed, 0.6 bedstand, 1 ceiling)
    height_map: dict = None
    
    # Projection mapping
    projector_test_pattern_threshold: int = 30
    wall_aspect: float = 16/9
    
    def __post_init__(self):
        if self.height_map is None:
            self.height_map = {
                "floor": 0.0,
                "couch": 0.35,
                "bed": 0.45,
                "chair": 0.4,
                "bedstand": 0.6,
                "desk": 0.7,
                "wall": 1.5
            }

DEFAULT_CONFIG = DetectorConfig()

# COCO labels useful for room - subset to keep Pi light
ROOM_LABELS = {
    1: "person",
    62: "chair",
    63: "couch",
    65: "bed",
    70: "toilet",  # ignore but placeholder
    72: "tv",
    73: "laptop",
    84: "book",
    13: "bench",
    # custom extensions for our use
    90: "lamp",      # extra
    91: "bedstand",  # extra
    92: "desk"
}

# Heuristic rules: what Sprite can do
WALKABLE_TYPES = {"floor", "desk", "table", "bedstand"}
SITTABLE_TYPES = {"bed", "couch", "chair", "bedstand"}
