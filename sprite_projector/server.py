from flask import Flask, send_from_directory, request, jsonify
from flask_cors import CORS
import os, json, time

# Pi 3 lightweight wrapper for sprite_projector
# Serves projector page + simple API that Pi Python can call
# to trigger lamp sequences, without coupling to any specific smart plug lib.

app = Flask(__name__, static_folder=".")
CORS(app)

ROOT = os.path.dirname(os.path.abspath(__file__))

# Abstract callbacks - replace in your own integration
lamp_on_hooks = []

def register_lamp_hook(fn):
    lamp_on_hooks.append(fn)

@app.route("/")
def idx():
    return send_from_directory(ROOT, "index.html")

@app.route("/<path:p>")
def static_files(p):
    return send_from_directory(ROOT, p)

@app.route("/api/room", methods=["POST"])
def set_room():
    data = request.get_json(force=True)
    with open(os.path.join(ROOT, "room_model.json"), "w") as f:
        json.dump(data, f, indent=2)
    return jsonify(ok=True, saved="room_model.json")

@app.route("/api/warp", methods=["POST"])
def set_warp():
    data = request.get_json(force=True)
    with open(os.path.join(ROOT, "warp.json"), "w") as f:
        json.dump(data, f, indent=2)
    return jsonify(ok=True, saved="warp.json")

@app.route("/api/sprite/spawn", methods=["POST"])
def spawn():
    # front-end polls via WS in full version; for now just ack
    # In kiosk mode you can call via JS bridge: fetch inside page
    return jsonify(ok=True, action="spawn", data=request.get_json(silent=True))

@app.route("/api/lamp/on", methods=["POST"])
def lamp_on():
    data = request.get_json(silent=True) or {}
    print(f"[lamp] on requested: {data}")
    for hook in lamp_on_hooks:
        try:
            hook(data)
        except Exception as e:
            print(f"[lamp hook error] {e}")
    # abstract success
    return jsonify(ok=True, lamp=data.get("id","lamp"), at=time.time())

@app.route("/api/demo/lamp_sequence", methods=["POST"])
def demo_seq():
    # triggers front-end via short polling file flag
    seq = {"t": time.time(), "cmd":"lampOnSequence", "id": (request.get_json(silent=True) or {}).get("id","lamp")}
    with open(os.path.join(ROOT, ".cmd.json"), "w") as f:
        json.dump(seq, f)
    return jsonify(ok=True, queued=seq)

@app.route("/api/cmd", methods=["GET"])
def get_cmd():
    # front-end polls this every 500ms when in Pi kiosk mode
    try:
        with open(os.path.join(ROOT, ".cmd.json")) as f:
            return jsonify(json.load(f))
    except:
        return jsonify(empty=True)

if __name__ == "__main__":
    # Pi 3: bind all, low thread count
    app.run(host="0.0.0.0", port=8000, threaded=True, debug=False)
