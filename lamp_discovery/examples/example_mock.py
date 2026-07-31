"""
Mock demo — runs without Pi / camera / plug.
Shows reusability: detector + identifier work on synthetic frames.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import cv2
from lamp_discovery import MockCamera, MockPlugController, LampDiscovery, LampDetector, BlinkIdentifier

def main():
    print("== Lamp Discovery Mock Demo ==")
    # Simulate 3 lamps, index 0 is YOUR lamp
    cam = MockCamera(idx_target=0, with_noise=True)
    plug = MockPlugController(initial=True)

    # Wire mock so camera brightness follows plug state (simulating real lamp)
    real_capture = cam.capture
    def capture_with_plug_sync():
        cam.set_plug_state(plug.is_on())
        return real_capture()
    cam.capture = capture_with_plug_sync

    # Custom blink identifier with faster settle for mock (no real bulb)
    discovery = LampDiscovery(
        detector=LampDetector(model="heuristic"),
        plug=plug,
        identifier=BlinkIdentifier(settle_ms=50, diff_threshold=5.0)
    )

    result = discovery.discover_from_camera(cam)
    print(f"Found {len(result.all_candidates)} candidates")
    for i,c in enumerate(result.all_candidates):
        print(f"  [{i}] bbox={c.bbox.x},{c.bbox.y},{c.bbox.w},{c.bbox.h}  lum={c.mean_luminance:.1f}  tap={c.tap_point}  score={c.score:.2f} source={c.source}")

    print(f"\nDiffs: {result.confidences}")
    if result.target:
        print(f"TARGET = index {result.target_index} at {result.target.tap_point}  center {result.target.center}")
        print(f"Animation should run to {discovery.get_animation_target(result)}")
    else:
        print("No target passed blink threshold — try lowering diff_threshold or checking plug linkage")

    # Visualize (save image if cv2.imshow not available headless)
    frame = capture_with_plug_sync()
    for i,c in enumerate(result.all_candidates):
        color = (0,255,0) if i==result.target_index else (0,165,255)
        cv2.rectangle(frame, (c.bbox.x,c.bbox.y), (c.bbox.x+c.bbox.w, c.bbox.y+c.bbox.h), color, 2)
        cv2.circle(frame, c.tap_point, 6, (255,0,255), -1)
        cv2.putText(frame, f"{i}:{c.mean_luminance:.0f}", (c.bbox.x, c.bbox.y-6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)

    cv2.imwrite("/tmp/lamp_discovery_mock.jpg", frame)
    print("Saved viz to /tmp/lamp_discovery_mock.jpg")

if __name__ == "__main__":
    main()
