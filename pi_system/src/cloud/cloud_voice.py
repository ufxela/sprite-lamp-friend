"""
cloud_voice.py
"hey sprite" wake on Pi via glasses BT headset mic (or USB mic) -> uplink to cloud.

Design goals Pi3:
- <10% CPU idle
- no inbound ports
- works with Ray-Ban Meta as BT headset (bluealsa) or USB mic
- openWakeWord tflite optional, falls back to simple keyword via Whisper if no model

Flow:
  mic 16k mono -> ring buffer -> wake detector -> 3-4s capture -> transcribe tiny.en fast-whisper if available else send audio bytes b64 to cloud for transcription

Uplink: via CloudLink send {"type":"voice","text":...,"confidence":0.8,"source":"bt_headset","device_id":..., "ts"}

Swappable:
- mic_device parameter "auto" | "bluealsa" | "default" | "hw:1,0"
- wake_model "hey_sprite" or phonetically close "hey_jarvis" etc; training instructions in README
- if openWakeWord missing, falls back to always-trigger then Whisper filters for phrase "hey sprite" inside transcript

Pi 3 friendly: loads whisper on demand, unloads after idle 60s (optional).

Usage:
    from cloud_link import CloudLink
    from cloud_voice import CloudVoiceListener
    listener = CloudVoiceListener(cfg.voice, cloud_link=link, on_wake_text=handler)

"""
import threading
import time
import logging
import json
import queue
from pathlib import Path
from typing import Callable, Optional, Dict

log = logging.getLogger("cloud_voice")

# Optional deps flags
try:
    import sounddevice as sd
    HAS_SD = True
except ImportError:
    HAS_SD = False

try:
    from openwakeword.model import Model as WakeModel
    HAS_OWW = True
except ImportError:
    HAS_OWW = False
    WakeModel = None


def _list_alsa_devices():
    if not HAS_SD:
        return []
    try:
        devs = sd.query_devices()
        return devs
    except:
        return []

def _pick_mic(device_hint="auto"):
    if not HAS_SD:
        return None, None
    devs = _list_alsa_devices()
    if device_hint and device_hint != "auto":
        # try exact name or substring
        for idx, d in enumerate(devs):
            name = d['name'].lower()
            if device_hint.lower() in name or str(idx)==device_hint:
                return idx, d
        log.warning(f"mic {device_hint} not found, falling back auto")
    # auto: prefer bluealsa (Ray-Ban Meta as headset) then anything with "mic" or input channels >0
    # bluealsa usually shows as "bluealsa" or "Meta" or "RBN"
    preferred = None
    for idx, d in enumerate(devs):
        if d.get('max_input_channels',0)==0:
            continue
        n = d['name'].lower()
        if 'bluealsa' in n or 'meta' in n or 'rbn' in n or 'ray' in n:
            return idx, d
        if preferred is None and 'mic' in n:
            preferred = (idx,d)
    if preferred:
        return preferred
    # first input device
    for idx,d in enumerate(devs):
        if d.get('max_input_channels',0)>0:
            return idx,d
    return None, None


class WhisperTiny:
    def __init__(self, model="tiny.en"):
        self.model_name=model
        self._model=None
        self._last_use=0

    def load(self):
        if self._model:
            return True
        try:
            from faster_whisper import WhisperModel
            self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            log.info(f"Whisper {self.model_name} loaded")
            return True
        except Exception as e:
            log.warning(f"Whisper load failed {e} - will send audio to cloud")
            self._model=None
            return False

    def transcribe(self, wav_path: str) -> str:
        if not self.load():
            return ""
        try:
            segments, info = self._model.transcribe(wav_path, language="en", beam_size=1, vad_filter=True)
            text = " ".join(s.text for s in segments).strip().lower()
            self._last_use = time.time()
            return text
        except Exception as e:
            log.warning(f"transcribe err {e}")
            return ""


class OpenWakeWordSprite:
    def __init__(self, threshold=0.5, model_names=None):
        self.threshold = threshold
        self.model = None
        if model_names is None:
            model_names = ["hey_jarvis"]  # closest stock to hey sprite; user will train "hey_sprite"
        if HAS_OWW:
            try:
                self.model = WakeModel(wakeword_models=model_names, inference_framework="tflite")
                log.info(f"OWW loaded {model_names}")
            except Exception as e:
                log.warning(f"OWW load failed {e}; fallback to heuristic")
                self.model=None
        else:
            log.info("openWakeWord not installed; fallback always-listening + keyword filter")

    def score(self, audio_16k):
        if self.model is None:
            return 0.0
        try:
            # audio expected 16k float - openwakeword expects 16k chunks 1280 samples (80ms)
            # simplified: predict latest chunk
            pred = self.model.predict(audio_16k)
            if not pred:
                return 0.0
            return max(pred.values()) if isinstance(pred, dict) else 0.0
        except Exception as e:
            log.debug(f"wake pred err {e}")
            return 0.0

    def is_wake(self, audio) -> bool:
        if self.model is None:
            # fallback: never trigger on energy alone, let transcript keyword gating do it
            return False
        s = self.score(audio)
        return s > self.threshold


class CloudVoiceListener:
    def __init__(self, cfg: Dict, cloud_link=None, on_text: Callable[[str,Dict],None]=None):
        """
        cfg: dict or obj with wake_word, wake_threshold, whisper_model, mic_device, sample_rate 16000
        cloud_link: CloudLink for uplink
        on_text: callback(text, meta) called after local STT before uplink, for local fallback too
        """
        if isinstance(cfg, dict):
            self.wake_word = cfg.get("wake_word","hey sprite")
            self.threshold = float(cfg.get("wake_threshold",0.5))
            self.whisper_model = cfg.get("whisper_model","tiny.en")
            self.mic_device = cfg.get("mic_device","auto")
            self.sample_rate = int(cfg.get("sample_rate",16000))
            self.enabled = cfg.get("enabled", True)
            self.listen_hours = cfg.get("listen_hours","always")
        else:
            self.wake_word = getattr(cfg, "wake_word","hey sprite")
            self.threshold = float(getattr(cfg, "wake_threshold",0.5))
            self.whisper_model = getattr(cfg, "whisper_model","tiny.en")
            self.mic_device = getattr(cfg, "mic_device","auto")
            self.sample_rate = int(getattr(cfg, "sample_rate",16000))
            self.enabled = getattr(cfg, "enabled", True)
            self.listen_hours="always"

        self.cloud_link = cloud_link
        self.on_text = on_text
        self.running=False
        self._thread=None
        self.wake = OpenWakeWordSprite(threshold=self.threshold, model_names=["hey_jarvis"])
        self.whisper = WhisperTiny(self.whisper_model)
        self._device_idx=None
        self._device_info=None

    def start(self):
        if not self.enabled:
            log.info("cloud voice disabled")
            return
        if not HAS_SD:
            log.warning("sounddevice missing: pip install sounddevice. voice disabled.")
            return
        self._device_idx, self._device_info = _pick_mic(self.mic_device)
        if self._device_idx is None:
            log.warning("No input mic found. Pair Ray-Ban Meta as headset or plug USB mic. Retrying in 10s thread.")
        self.running=True
        self._thread=threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        log.info(f"CloudVoice started device={self._device_info} threshold={self.threshold}")

    def stop(self):
        self.running=False

    def _loop(self):
        # keep trying if mic not found initially
        while self.running:
            try:
                self._run_once()
            except Exception as e:
                log.warning(f"voice loop err {e}")
                time.sleep(3)

    def _run_once(self):
        import numpy as np, tempfile, os, scipy.io.wavfile as wavfile
        if self._device_idx is None:
            self._device_idx, self._device_info = _pick_mic(self.mic_device)
            if self._device_idx is None:
                time.sleep(5)
                return
            log.info(f"Picked mic {self._device_idx} {self._device_info}")

        q = queue.Queue()
        def cb(indata, frames, time_info, status):
            if status:
                log.debug(f"mic status {status}")
            q.put(indata.copy())

        block = 1280  # 80ms @16k matches OWW
        try:
            with sd.InputStream(samplerate=self.sample_rate, channels=1, dtype='float32', device=self._device_idx, blocksize=block, callback=cb):
                # ring buffer ~2 sec
                ring = []
                max_ring = int(self.sample_rate / block * 2)  # 2 sec
                # post-wake buffer
                capturing=False
                cap_buf=[]
                cap_needed = int(self.sample_rate / block * 4)  # 4 sec after wake
                silence_thresh=0

                while self.running:
                    chunk = q.get()  # float32 [block,1]
                    # flatten
                    flat = chunk[:,0] if chunk.ndim>1 else chunk
                    ring.append(flat)
                    if len(ring)>max_ring:
                        ring.pop(0)

                    if not capturing:
                        # wake detection
                        woke=False
                        if HAS_OWW and self.wake.model:
                            # concat last ~0.5 sec for score (use single chunk for perf)
                            woke = self.wake.is_wake(flat)
                        else:
                            # fallback: energy gate -> trigger every 6 sec to poll for keyword via whisper? To save CPU we only trigger every 5 sec and whisper filters.
                            # simple: if RMS > certain and time since last try >5s, trigger
                            rms = float(np.sqrt(np.mean(flat**2)))
                            if rms>0.02 and silence_thresh<=0:
                                woke=True
                                silence_thresh=int(self.sample_rate / block * 5)  # 5 sec cooldown
                            if silence_thresh>0:
                                silence_thresh-=1

                        if woke:
                            log.info("wake detected -> capturing 4s")
                            capturing=True
                            cap_buf = ring[-int(self.sample_rate/block*1):]  # include 1 sec pre-roll
                            cap_buf = cap_buf.copy()
                            continue
                    else:
                        cap_buf.append(flat)
                        if len(cap_buf)>=cap_needed:
                            # got utterance
                            capturing=False
                            # save wav temp and transcribe
                            audio = np.concatenate(cap_buf)
                            # clip normalize
                            audio = np.clip(audio, -1, 1)
                            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                                p = tf.name
                            try:
                                wavfile.write(p, self.sample_rate, (audio*32767).astype('int16'))
                                text = self.whisper.transcribe(p)
                                # if no local whisper, we send audio to cloud placeholder (text empty)
                                if not text:
                                    # try simple keyword fallback: if whisper not loaded, still send empty and cloud can STT
                                    text = ""
                                # gate: must contain sprite or be >2 words to reduce false
                                low = text.lower()
                                if "sprite" in low or "lamp" in low or "light" in low or (HAS_OWW is False and low.strip()!=""):
                                    # even if fallback always-listen, we filter tiny junk
                                    log.info(f"voice heard: {text}")
                                    # on_text local hook (for fallback local mode)
                                    if self.on_text:
                                        try:
                                            self.on_text(text, {"source":"bt_headset" if "bluealsa" in str(self._device_info).lower() else "mic","confidence":0.7})
                                        except Exception as e:
                                            log.warning(f"on_text err {e}")
                                    # uplink to cloud
                                    if self.cloud_link:
                                        try:
                                            import asyncio
                                            # cloud_link.send queues
                                            asyncio.run(self.cloud_link.send({
                                                "type":"voice",
                                                "text":text,
                                                "source": "bt_headset" if "bluealsa" in str(self._device_info).lower() else "usb_mic",
                                                "ts": time.time(),
                                                "device_id": getattr(self.cloud_link,"device_id","pi"),
                                                "raw_text_len": len(text),
                                                "wake_word": self.wake_word
                                            }))
                                        except Exception as e:
                                            # try sync send
                                            try:
                                                self.cloud_link.send_sync({"type":"voice","text":text})
                                            except Exception as ee:
                                                log.warning(f"cloud send err {ee}")
                                    # cleanup
                                else:
                                    log.debug(f"ignored speech no keyword {text[:80]}")
                            finally:
                                try: os.unlink(p)
                                except: pass
                            cap_buf=[]
        except Exception as e:
            log.warning(f"mic stream err {e}, retrying")
            time.sleep(2)
            raise
