"""
Voice layer - Reusable for Pi 3 + Ray-Ban Meta

Modes:
1. meta_bridge (default, most reliable):
   Phone runs Meta View app. Our companion shim (see meta_bridge.py) opens a
   WebSocket to Pi on same WiFi. Ray-Ban mic -> phone STT keyword spotting
   -> Pi gets text "hey sprite turn my light on" -> Pi executes.
   Pros: no BT pairing hell, uses Meta's built-in beamforming/noise cancellation.
   Cons: needs phone helper app / Shortcut.

2. direct_mic:
   Pair Ray-Ban Meta as Bluetooth headset to Pi (HFP). Pi sees it as ALSA device
   "bluealsa". Run openWakeWord locally, then faster-whisper tiny.en.

3. test_keyboard:
   Type command in Web UI for testing without voice hardware.

Architecture is abstract: VoiceListener yields Command events, glue code doesn't care which mic.

Pi 3 note: tiny.en whisper ~0.8-1.2 sec latency, ~180MB RAM. Acceptable. Use vosk if RAM constrained.
"""
import queue
import threading
from dataclasses import dataclass
from typing import Callable, Optional

@dataclass
class VoiceCommand:
    text: str
    intent: str  # "lamp_on", "lamp_off", "hey_sprite"
    confidence: float
    source: str  # "meta_bridge" | "direct_mic" | "keyboard"

class VoiceListenerBase:
    def __init__(self, on_command: Callable[[VoiceCommand], None]):
        self.on_command = on_command
        self.running = False

    def start(self): self.running=True
    def stop(self): self.running=False

# ------------------------------------------------------------------
# Wake word detection (Pi 3 friendly - openWakeWord)
# ------------------------------------------------------------------
class OpenWakeWordDetector:
    def __init__(self, threshold=0.5, model_names=["hey_sprinkle"]):  # reuse "hey sprinkle" ~ "hey sprite" phonetically close, tune later
        # You will train custom model: "hey sprite"
        # Tool: https://github.com/dscripka/openWakeWord#training-your-own-models
        # For now we proxy via phrase inclusion
        self.threshold = threshold
        try:
            from openwakeword.model import Model
            self.model = Model(wakeword_models=model_names, inference_framework="tflite")
        except Exception as e:
            print(f"[WakeWord] openWakeWord not available ({e}), falling back to keyword substring")
            self.model = None

    def is_wake(self, audio_chunk) -> bool:
        if self.model is None:
            return True  # fallback: always pass to STT
        scores = self.model.predict(audio_chunk)
        # simplified - real implementation loops
        return max(scores.values()) > self.threshold if scores else False

# ------------------------------------------------------------------
# faster-whisper STT
# ------------------------------------------------------------------
class WhisperSTT:
    def __init__(self, model="tiny.en"):
        self.model_name = model
        self._model = None

    def load(self):
        try:
            from faster_whisper import WhisperModel
            # Pi 3: use int8, cpu only
            self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
        except ImportError:
            print("[STT] faster-whisper missing, install requirements.txt")
            self._model = None

    def transcribe(self, audio_path_or_bytes) -> str:
        if not self._model: self.load()
        if not self._model:
            return ""
        segments, _ = self._model.transcribe(audio_path_or_bytes, language="en", beam_size=1)
        return " ".join(s.text for s in segments).lower()

# ------------------------------------------------------------------
# Intent parser - keep dumb and reusable
# ------------------------------------------------------------------
def parse_intent(text: str) -> str:
    t = text.lower()
    if "sprite" not in t:
        # We still accept bare command in test mode
        pass
    if "light on" in t or "lamp on" in t or "turn on" in t:
        return "lamp_on"
    if "light off" in t or "lamp off" in t or "turn off" in t:
        return "lamp_off"
    if "hey sprite" in t or "hi sprite" in t or "hey bright" in t:  # bright is misheard sprite
        return "hey_sprite"
    return "unknown"

# ------------------------------------------------------------------
# Meta Bridge listener - phone forwards audio/text
# ------------------------------------------------------------------
class MetaBridgeListener(VoiceListenerBase):
    """
    Ray-Ban Meta doesn't expose open BT mic to 3rd party devs easily.
    Best path today: Phone on same WiFi runs tiny forwarder.
    
    Options A (no-code):
      iOS Shortcut: "When Ray-Ban Meta hears Hey Meta, send text" -> Webhook to Pi http://pi.local:8080/api/voice
    Options B (app):
      Android app using Meta Wearable SDK (closed beta, request access). Forwards mic chunks via WS.
    Options C (BT HFP hack):
      Pair glasses as headset, treat as direct_mic.

    This server accepts all three via simple WS+HTTP endpoint.
    """
    def __init__(self, port=8765, on_command=None):
        super().__init__(on_command)
        self.port = port
        self._thread = None

    def start(self):
        super().start()
        import asyncio, websockets, json, http.server, socketserver, threading

        # Reuse Flask Web UI already in main - this is separate lightweight WS for voice
        async def ws_handler(ws):
            async for msg in ws:
                try:
                    data = json.loads(msg)
                    text = data.get("text","") or data.get("transcript","")
                except:
                    text = str(msg)
                intent = parse_intent(text)
                if intent != "unknown":
                    self.on_command(VoiceCommand(text=text, intent=intent, confidence=0.8, source="meta_bridge"))
        
        def run_ws():
            asyncio.run(self._run_ws(ws_handler))

        self._thread = threading.Thread(target=run_ws, daemon=True)
        self._thread.start()

    async def _run_ws(self, handler):
        import websockets
        async with websockets.serve(handler, "0.0.0.0", self.port):
            while self.running:
                await __import__("asyncio").sleep(1)
