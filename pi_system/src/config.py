"""
Config loader - Pydantic + YAML with env overrides
Pi 3 friendly, no heavy deps
"""
import yaml
from pathlib import Path
from pydantic import BaseModel
from typing import List, Optional

class SystemConfig(BaseModel):
    room_size_ft: List[int] = [11,11]
    projector_resolution: List[int] = [1920,1080]
    camera_resolution: List[int] = [1640,1232]
    fps: int = 15

class CameraConfig(BaseModel):
    module: str = "picamera2"
    rotation: int = 0
    auto_exposure: bool = True

class ProjectorConfig(BaseModel):
    display: str = ":0"
    fullscreen: bool = True
    keystone_correction: bool = True
    brightness: int = 100

class SmartPlugConfig(BaseModel):
    driver: str = "mock"
    lamp_name: str = "bedstand"
    host: Optional[str] = None
    username: str = ""
    password: str = ""
    timeout_s: int = 5

class VoiceConfig(BaseModel):
    mode: str = "meta_bridge"  # meta_bridge|direct_mic|cloud|test_keyboard
    wake_word: str = "hey sprite"
    wake_threshold: float = 0.5
    stt_engine: str = "faster_whisper"
    whisper_model: str = "tiny.en"
    command_phrases: List[str] = ["turn my light on"]
    mic_device: str = "auto"  # auto picks bluealsa (Ray-Ban Meta BT headset) first
    enabled: bool = True
    sample_rate: int = 16000

class CloudConfig(BaseModel):
    enabled: bool = False
    relay_url: str = "ws://localhost:8000/ws/device"
    token_path: str = "data/cloud/token.json"
    device_id: Optional[str] = None
    heartbeat_s: int = 20
    wake_word_enabled: bool = True
    reconnect: bool = True

class Config(BaseModel):
    system: SystemConfig = SystemConfig()
    camera: CameraConfig = CameraConfig()
    projector: ProjectorConfig = ProjectorConfig()
    smart_plug: SmartPlugConfig = SmartPlugConfig()
    voice: VoiceConfig = VoiceConfig()
    cloud: CloudConfig = CloudConfig()
    paths: dict = {}
    web_ui: dict = {}

def load_config(path="config.yaml") -> Config:
    p = Path(path)
    if not p.exists():
        return Config()
    with open(p) as f:
        data = yaml.safe_load(f) or {}
    return Config(**{k: v for k, v in data.items() if k in Config.model_fields})
    # note: nested pydantic will validate submodels
