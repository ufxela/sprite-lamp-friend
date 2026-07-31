"""
Projector display abstraction for Pi 3 + cheap Amazon projector.

The Pi drives projector via HDMI (often as a second framebuffer).
We want:
 - fullscreen pattern display with minimal latency
 - works over HDMI directly, not just X11 window hacks
 - fallback to headless for CI/dev

Design for reusability:
 - projector.py knows NOTHING about calibration logic
 - it just implements display(image) -> blocks until visible
 - calibrator.py decides what to display

Two backends:
 - PygameBackend (preferred, light, no browser needed on Pi)
 - WebBackend (serve HTTP, open browser fullscreen - useful if projector is on same Pi and you control via ssh)
 - NullBackend (for tests)

On Pi 3 Raspbian:
    export DISPLAY=:0
    python -m calibration.projector --test  # shows white/black flash

If you have dual display (Pi LCD + HDMI projector), set:
    SDL_VIDEO_FULLSCREEN_HEAD=1  for second head
"""
import time
from typing import Optional
import numpy as np

from .config import CalibrationConfig

try:
    import cv2
except ImportError:
    cv2 = None


class ProjectorBase:
    def display(self, image: np.ndarray, hold_ms: int = 500):
        raise NotImplementedError

    def display_white(self, hold_ms: int = 500):
        h, w = self.config.projector_height, self.config.projector_width if hasattr(self, 'config') else (720, 1280)
        white = np.ones((h, w, 3), dtype=np.uint8) * 255
        self.display(white, hold_ms)

    def display_black(self, hold_ms: int = 500):
        h, w = self.config.projector_height, self.config.projector_width if hasattr(self, 'config') else (720, 1280)
        black = np.zeros((h, w, 3), dtype=np.uint8)
        self.display(black, hold_ms)

    def close(self):
        pass


class PygameProjector(ProjectorBase):
    """Best for Pi 3 - direct fullscreen via pygame, no Chromium needed."""
    def __init__(self, cfg: CalibrationConfig):
        self.config = cfg
        import pygame
        pygame.init()
        # Try to hide mouse, fullscreen on HDMI
        self.pygame = pygame
        # Use 0,0 then scale - cheap projectors often letterbox, so we keep native res
        self.screen = pygame.display.set_mode(
            (cfg.projector_width, cfg.projector_height),
            pygame.FULLSCREEN | pygame.NOFRAME | pygame.HWSURFACE | pygame.DOUBLEBUF
        )
        pygame.mouse.set_visible(False)
        self.clock = pygame.time.Clock()

    def display(self, image: np.ndarray, hold_ms: int = 500):
        # image is BGR from OpenCV, pygame needs RGB
        if image.shape[2] == 3:
            rgb = image[:, :, ::-1]
            # convert to surface: need transpose (w,h)
            rgb = np.transpose(rgb, (1, 0, 2))  # actually pygame.surfarray expects w x h
            # Simpler: use surfarray
            surface = self.pygame.surfarray.make_surface(rgb)
        else:
            surface = self.pygame.surfarray.make_surface(np.stack([image]*3, axis=-1))
        # Scale to projector res if needed
        if surface.get_size() != (self.config.projector_width, self.config.projector_height):
            surface = self.pygame.transform.scale(surface, (self.config.projector_width, self.config.projector_height))
        self.screen.blit(surface, (0, 0))
        self.pygame.display.flip()

        # pump events so window stays responsive on Raspbian
        start = self.pygame.time.get_ticks()
        while self.pygame.time.get_ticks() - start < hold_ms:
            for event in self.pygame.event.get():
                if event.type == self.pygame.KEYDOWN and event.key == self.pygame.K_ESCAPE:
                    return
            self.clock.tick(60)

    def close(self):
        try:
            self.pygame.quit()
        except Exception:
            pass


class WebProjector(ProjectorBase):
    """
    Serves a tiny HTTP server, projector machine opens browser to / .
    Useful when Pi is headless over SSH but projector is HDMI.
    """
    def __init__(self, cfg: CalibrationConfig, port: int = 8080):
        self.config = cfg
        self.port = port
        self.last_image = np.zeros((cfg.projector_height, cfg.projector_width, 3), dtype=np.uint8)
        self._start_server()

    def _start_server(self):
        import threading
        from http.server import HTTPServer, BaseHTTPRequestHandler
        import base64

        projector = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                # serve latest image as base64 inline
                jpg = projector._encode_jpg(projector.last_image)
                b64 = base64.b64encode(jpg).decode()
                html = f"""
                <html><head><style>
                body{{margin:0;background:black;overflow:hidden}}
                img{{width:100vw;height:100vh;object-fit:fill}}
                </style><meta http-equiv="refresh" content="0.5"></head>
                <body><img src="data:image/jpeg;base64,{b64}"></body></html>
                """
                self.wfile.write(html.encode())

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("0.0.0.0", self.port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        print(f"[projector] WebProjector at http://pi-ip:{self.port} - open fullscreen there")

    def _encode_jpg(self, img):
        if cv2 is None:
            return img.tobytes()
        _, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        return buf.tobytes()

    def display(self, image: np.ndarray, hold_ms: int = 500):
        self.last_image = image.copy()
        time.sleep(hold_ms / 1000.0)

    def close(self):
        try:
            self.server.shutdown()
        except Exception:
            pass


class NullProjector(ProjectorBase):
    def __init__(self, cfg: CalibrationConfig):
        self.config = cfg

    def display(self, image: np.ndarray, hold_ms: int = 500):
        if cfg.debug if (cfg:=getattr(self, 'config', None)) else False:
            print(f"[NullProjector] would display {image.shape}, hold {hold_ms}ms")
        time.sleep(0.05)


def create_projector(cfg: CalibrationConfig, backend: str = "auto") -> ProjectorBase:
    if backend == "null":
        return NullProjector(cfg)
    if backend == "web":
        return WebProjector(cfg)
    if backend == "auto":
        try:
            return PygameProjector(cfg)
        except Exception as e:
            print(f"[projector] Pygame failed ({e}), falling back to WebProjector")
            try:
                return WebProjector(cfg)
            except Exception:
                return NullProjector(cfg)
    raise ValueError(f"Unknown backend {backend}")
