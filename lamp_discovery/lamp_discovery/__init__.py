from .types import BoundingBox, LampCandidate, DiscoveryResult
from .detector import LampDetector
from .plug_controller import SmartPlugController, MockPlugController, TPLinkKasaController, TapoController, TuyaController, ShellyController
from .identifier import BlinkIdentifier
from .discovery import LampDiscovery
from .camera import Camera, MockCamera, PiCameraModuleV2

__all__ = [
    "BoundingBox", "LampCandidate", "DiscoveryResult",
    "LampDetector",
    "SmartPlugController", "MockPlugController",
    "TPLinkKasaController", "TapoController", "TuyaController", "ShellyController",
    "BlinkIdentifier",
    "LampDiscovery",
    "Camera", "MockCamera", "PiCameraModuleV2",
]

# Optional convenience factory for quick start
def create_discovery(plug=None, model="auto"):
    return LampDiscovery(
        detector=LampDetector(model=model),
        plug=plug or MockPlugController(),
        identifier=BlinkIdentifier()
    )
