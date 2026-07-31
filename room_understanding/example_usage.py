"""
example_usage.py - shows reusable API for both Pi and dev laptop

Run on Pi 3:
    python3 example_usage.py --camera pi

Run on laptop with test image:
    python3 example_usage.py --image test_room.jpg

Pi 3 performance target: 2-3 fps with heuristic, 1 fps with tflite MobileNet
"""
import argparse
import cv2
from room_understanding import create_room_api
from room_understanding.models import Polygon

def run_with_image(image_path: str):
    api = create_room_api(room_width_ft=11, room_depth_ft=11)
    frame = cv2.imread(image_path)
    if frame is None:
        print(f"Could not load {image_path}, using synthetic test pattern")
        frame = synthetic_test_frame()
    
    model = api.update(frame)
    
    print("=== Room Model ===")
    print(f"Surfaces: {len(model.surfaces)}")
    for s in model.surfaces:
        print(f"  {s.id} [{s.type}] walkable={s.is_walkable} sittable={s.is_sittable} poly={s.polygon.points[:2]}...")
    print(f"Interactables: {len(model.interactables)}")
    for it in model.interactables:
        print(f"  {it.id} {it.type} center={it.center} conf={it.confidence:.2f} candidate_lamp={it.is_lamp_target_candidate}")
    print(f"Obstacles: {len(model.obstacles)}")
    lamp = api.get_lamp()
    if lamp:
        print(f"Primary lamp: {lamp.id} at {lamp.center}")
        # path demo for Sprite
        start = (0.5, 0.9)  # bottom center (where projector likely)
        end = lamp.center
        path = api.find_path(start, end)
        print(f"Path from {start} to lamp: {len(path)} waypoints")
        print(f"  walkable check start {api.is_walkable(start)} end {api.is_walkable(end)}")
        # navmesh preview
        nav = api.navmesh(grid_res=20)
        print(f"Navmesh walkable cells: {nav.sum()}/{nav.size}")
    else:
        print("No lamp found - check lighting / priors")
    
    # projector coords
    proj_area = api.get_projectable_area()
    if proj_area:
        print(f"Projectable area: {proj_area.points}")

def synthetic_test_frame():
    """Creates 640x480 pattern matching described room: bed left, couch right, lamp center wall"""
    w,h=640,480
    img = np.zeros((h,w,3), dtype=np.uint8)
    img[:] = (60,60,60)  # dark wall
    # wall lower bound
    cv2.rectangle(img, (0,0), (w,int(h*0.62)), (85,85,90), -1)
    # floor
    cv2.fillPoly(img, [np.array([[20,int(h*0.64)],[w-20,int(h*0.64)],[w-5,h-5],[5,h-5]])], (70,60,50))
    # bed left
    cv2.rectangle(img, (10,int(h*0.68)), (int(w*0.4), h-20), (40,35,60), -1)
    # couch right
    cv2.rectangle(img, (int(w*0.62), int(h*0.70)), (w-10, h-15), (55,65,80), -1)
    # lamp warm bright spot on wall center
    cv2.circle(img, (int(w*0.52), int(h*0.32)), 14, (120,190,255), -1)  # BGR warm
    cv2.circle(img, (int(w*0.52), int(h*0.32)), 26, (90,160,230), -1)
    # bedstand under lamp
    cv2.rectangle(img, (int(w*0.45), int(h*0.42)), (int(w*0.59), int(h*0.58)), (50,50,45), -1)
    return img

def run_with_pi_camera():
    try:
        # picamera2 modern stack on Bullseye
        from picamera2 import Picamera2
        picam = Picamera2()
        config = picam.create_still_configuration(main={"size": (640,480)})
        picam.configure(config)
        picam.start()
        import time; time.sleep(0.5)
        api = create_room_api()
        print("Capturing from Pi Camera Module v2...")
        frame = picam.capture_array()
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)  # picamera2 gives RGB
        model = api.update(frame)
        print(f"Detected {len(model.interactables)} objects, lamp={api.get_lamp()}")
        picam.stop()
    except ImportError:
        print("picamera2 not installed, trying legacy picamera")
        import picamera, io, time
        import numpy as np
        stream = io.BytesIO()
        with picamera.PiCamera() as cam:
            cam.resolution = (640,480)
            cam.start_preview()
            time.sleep(1)
            cam.capture(stream, format='jpeg')
        data = np.frombuffer(stream.getvalue(), dtype=np.uint8)
        frame = cv2.imdecode(data, 1)
        api = create_room_api()
        model = api.update(frame)
        print(f"[legacy] model: {len(model.interactables)} objs")

if __name__ == "__main__":
    import numpy as np
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=str, default=None)
    parser.add_argument("--camera", choices=["pi"], default=None)
    args = parser.parse_args()
    if args.camera=="pi":
        run_with_pi_camera()
    else:
        run_with_image(args.image or "nonexistent.jpg")
