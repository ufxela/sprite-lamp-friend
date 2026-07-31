# Sprite Projector — Test / Demo Helpers

## Run without Pi hardware

```bash
python -m venv .venv
source .venv/bin/activate
pip install opencv-python-headless numpy Pillow flask pyyaml pydantic
# mock run
cd src
python main.py --config ../config.yaml.example
```

Then in another terminal:
```bash
curl -X POST http://localhost:8080/api/voice -H "Content-Type: application/json" -d '{"text":"hey sprite turn my light on"}'
```

You should see Sprite animate (written to /tmp/sprite_current.jpg) and Flask /video_feed return jpeg.

## Adding a new smart plug brand

1. Open `src/smart_plug/base.py`
2. Add class:
```python
class MyPlug(PlugBase):
    async def turn_on(self): ...
    async def turn_off(self): ...
    async def is_on(self): return True
```
3. Register: `REGISTRY["myplug"]=MyPlug`
4. Set `smart_plug.driver: myplug` in config.yaml

No other code changes needed — glue uses abstraction.

## Adding a new voice mode

Add class inheriting `VoiceListenerBase` in `src/voice/__init__.py`, then expose in VoiceRouter.

## Future: structured light Gray code

For dense mapping (if cheap projector distortion is bad):
- Implement `calibration/graycode.py` that projects 10-frame Gray sequence, camera captures, decode per pixel -> dense H.
- Keep interface same: `get_warp_matrix()`.

Keep it Pi3-friendly: run calibration only once at setup, not per frame.

## Reusability note

This is deliberately modular so other subagents building projector app, room vision, etc can replace modules:
- Replace RoomAnalyzer with YOLO v8 detector — just keep return format {objects, walkable}
- Replace SpriteAnimator with web-artifact canvas — just implement show_image()

All speak via simple python dicts/numpy images.
