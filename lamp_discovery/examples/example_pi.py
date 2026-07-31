"""
Pi 3 + Pi Camera Module v2 example.
Install on Pi: pip install -r ../requirements.txt

Usage:
  python example_pi.py --plug kasa --host 192.168.1.42 --model heuristic

Model choices:
  heuristic — fastest (~0.5s), good for your 11x11 room
  ssd       — if you have MobileNet-SSD Caffe model downloaded
  yolo      — slow on Pi 3 but okay for one-time calibration

Blink test will toggle your lamp -- warn user before!
"""
import argparse
import time
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from lamp_discovery import LampDiscovery, LampDetector, BlinkIdentifier
from lamp_discovery.camera import PiCameraModuleV2, MockCamera
from lamp_discovery.plug_controller import MockPlugController, TPLinkKasaController, TapoController, ShellyController

def get_plug(args):
    if args.plug == "kasa":
        return TPLinkKasaController(args.host)
    elif args.plug == "tapo":
        return TapoController(args.host)
    elif args.plug == "shelly":
        return ShellyController(args.host)
    else:
        print("Using MockPlug -- will not actually toggle!")
        return MockPlugController()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plug", choices=["mock","kasa","tapo","shelly"], default="mock")
    ap.add_argument("--host", type=str, default="192.168.1.1", help="IP of plug")
    ap.add_argument("--model", choices=["auto","heuristic","ssd","yolo"], default="heuristic")
    ap.add_argument("--settle", type=int, default=800, help="ms to wait after toggle for bulb + AE")
    args = ap.parse_args()

    try:
        cam = PiCameraModuleV2(resolution=(640,480))
    except Exception as e:
        print(f"Pi Camera not found ({e}), using MockCamera")
        cam = MockCamera()

    plug = get_plug(args)
    discovery = LampDiscovery(
        detector=LampDetector(model=args.model),
        plug=plug,
        identifier=BlinkIdentifier(settle_ms=args.settle, diff_threshold=12.0)
    )

    print(f"Room scan with {args.model} — ensure projector shows flat white to help detection")
    print("Capturing...")

    # Give time for AE
    time.sleep(1)
    result = discovery.discover_from_camera(cam)
    print(f"Candidates: {len(result.all_candidates)}")
    for i,c in enumerate(result.all_candidates):
        print(f" [{i}] {c.bbox} tap={c.tap_point} lum={c.mean_luminance:.1f} score={c.score:.2f}")

    if result.target:
        print(f"\n*** YOUR LAMP -> index {result.target_index} tap {result.target.tap_point} ***")
        print(f"Use for animation: projector_xy = H_map({result.target.tap_point})")
        # Optionally save result JSON for projection mapper
        import json, pathlib
        out = pathlib.Path("last_discovery.json")
        out.write_text(json.dumps(result.to_dict(), indent=2))
        print(f"Saved {out}")
    else:
        print("\nNo lamp passed blink test. Diff scores:", result.confidences)
        print("Hints: increase room darkness, check plug IP, lower diff_threshold to 6-8")

    if hasattr(cam, "close"): cam.close()

if __name__ == "__main__":
    main()
