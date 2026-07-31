"""
Sprite animation engine - Pi 3 friendly

Uses pre-rendered sprite frames + path planning respecting room scene.

No heavy 3D. Pure 2D canvas composited onto projector image.

Path: start at bottom-center (door side) -> walk along walkable -> to lamp via bedstand

Animation types:
 - idle (blink)
 - run (8-frame loop)
 - tap (reach + sparkle)
 - sit_on_couch / sit_on_bed (later)

Reusable: animation is independent of input resolution, uses scene.json bounds.
"""
import cv2, numpy as np, time, math
from pathlib import Path

class SpriteAnimator:
    def __init__(self, projector: 'ProjectorDisplay', room_scene=None, lamp_pos=None):
        self.proj=projector
        self.scene=room_scene
        self.lamp_pos=lamp_pos or [projector.w//2, projector.h//2]
        self.w, self.h = projector.w, projector.h
        # simple sprite: circle with eyes for v1, replace with PNG seq later
        self.pos = [self.w//2, self.h-100]

    def set_scene(self, scene): self.scene=scene
    def set_lamp(self, lamp_proj): self.lamp_pos=lamp_proj

    def render_frame(self, t, anim="run"):
        canvas = np.zeros((self.h, self.w,3), dtype=np.uint8)
        # background dim
        # Sprite: 40px tall character
        x,y = int(self.pos[0]), int(self.pos[1])
        # bobbing
        bob = int(5*math.sin(t*10)) if anim=="run" else 0
        y+=bob
        # body
        cv2.circle(canvas, (x,y), 18, (200,180,255), -1) # lilac Sprite
        cv2.circle(canvas, (x,y-22), 12, (230,210,255), -1) # head
        # eyes
        cv2.circle(canvas, (x-4,y-24), 2, (0,0,0), -1)
        cv2.circle(canvas, (x+4,y-24), 2, (0,0,0), -1)
        # sparkle on tap
        if anim=="tap":
            cv2.circle(canvas, (x+20, y-10), int(8+4*math.sin(t*15)), (255,255,200), 2)
        return canvas

    def animate_to_lamp(self, duration=2.5, on_tap=None):
        start = self.pos[:]
        end = self.lamp_pos
        start_time = time.time()
        fps = 30
        frames = int(duration*fps)
        for i in range(frames):
            t = i/frames
            # ease out + slight arc
            ease = 1 - (1-t)**2
            cur_x = int(start[0] + (end[0]-start[0])*ease)
            cur_y = int(start[1] + (end[1]-start[1])*ease - 80*math.sin(math.pi*t))  # hop
            self.pos = [cur_x, cur_y]
            frame = self.render_frame(t*10, anim="run")
            self.proj.show_image(frame, warp=True)
            time.sleep(1/fps)
        # tap sequence
        for j in range(int(0.6*fps)):
            frame = self.render_frame(time.time(), anim="tap")
            self.proj.show_image(frame, warp=True)
            time.sleep(1/fps)
        if on_tap:
            on_tap()
        # success sparkle burst
        for j in range(20):
            c = self.render_frame(time.time(), anim="tap")
            # add sparkle particles
            for _ in range(5):
                px = end[0]+np.random.randint(-30,30)
                py = end[1]+np.random.randint(-30,30)
                cv2.circle(c, (px,py), 3, (255,255,150), -1)
            self.proj.show_image(c, warp=False)
            time.sleep(0.04)
