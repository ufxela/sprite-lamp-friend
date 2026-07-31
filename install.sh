#!/bin/bash
# Sprite Projector - One-Line Pi 3 Installer (Raspbian Bookworm / Bullseye)
# Reusable, idempotent - safe to re-run after design changes
# Usage: curl -sSL https://raw.githubusercontent.com/<you>/sprite-projector/main/install.sh | bash
# Or: git clone ... && cd sprite-projector && chmod +x install.sh && ./install.sh
set -e

ROOT="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
echo "[Sprite] Root: $ROOT"
echo "[Sprite] Pi 3 / Raspbian setup starting..."

# --- Helpers ---
is_pi() { grep -q "Raspberry" /proc/cpuinfo 2>/dev/null || arch | grep -q arm; }
has_apt() { command -v apt >/dev/null 2>&1; }

# --- 1. System deps (apt) ---
if has_apt; then
  echo "[1/8] Installing system packages..."
  sudo apt update
  sudo apt install -y \
    python3-pip python3-venv python3-opencv python3-numpy \
    libatlas-base-dev libopenjp2-7 libjpeg-dev zlib1g-dev \
    libcamera-apps libcamera-dev libcap-dev \
    v4l-utils alsa-utils pulseaudio pavucontrol \
    ffmpeg git \
    chromium-browser unclutter x11-xserver-utils \
    python3-picamera2 python3-libcamera python3-kms++ \
    python3-prctl || {
      # Bullseye fallback: picamera2 name differs
      sudo apt install -y python3-picamera2 || true
      sudo apt install -y chromium || true
    }
else
  echo "[1/8] No apt found - assuming dev laptop, skipping sysdeps"
fi

# --- 2. HDMI / Cheap Amazon Projector quirks (Pi 3) ---
echo "[2/8] Configuring HDMI for cheap Amazon projector..."
CONFIG_TXT="/boot/config.txt"
if [ ! -f "$CONFIG_TXT" ]; then CONFIG_TXT="/boot/firmware/config.txt"; fi
if [ -f "$CONFIG_TXT" ]; then
  sudo cp "$CONFIG_TXT" "$CONFIG_TXT.bak.$(date +%s)" || true
  # Idempotent append if missing
  add_if_missing() { grep -qF "$1" "$CONFIG_TXT" || echo "$1" | sudo tee -a "$CONFIG_TXT" >/dev/null; }
  add_if_missing "hdmi_force_hotplug=1"
  add_if_missing "hdmi_group=2"
  add_if_missing "hdmi_mode=82  # 1080p 60Hz - works for most cheap 720p/1080p projectors downscaling"
  add_if_missing "disable_overscan=1"
  add_if_missing "overscan_left=0"
  add_if_missing "overscan_right=0"
  add_if_missing "overscan_top=0"
  add_if_missing "overscan_bottom=0"
  add_if_missing "config_hdmi_boost=7  # cheap HDMI cables"
  add_if_missing "hdmi_drive=2  # normal HDMI mode (sound on HDMI)"
  add_if_missing "gpu_mem=128  # Pi 3 needs gpu mem for camera+display"
  add_if_missing "dtoverlay=vc4-kms-v3d"
  echo "  -> wrote HDMI tweaks to $CONFIG_TXT (requires reboot to take effect)"
else
  echo "  -> no $CONFIG_TXT found (non-Pi?), skipping"
fi

# --- 3. Pi Camera Module v2 enable ---
echo "[3/8] Enabling Pi Camera Module v2..."
if is_pi; then
  if command -v raspi-config >/dev/null 2>&1; then
    sudo raspi-config nonint do_camera 0 || true
    sudo raspi-config nonint do_legacy 0 || true
  fi
  # Modern libcamera stack needs this
  if [ -f "$CONFIG_TXT" ]; then
    add_if_missing "camera_auto_detect=1"
  fi
  echo "  Testing camera..."
  if command -v libcamera-hello >/dev/null 2>&1; then
    libcamera-hello --list-cameras || echo "  [warn] No camera yet - check ribbon cable, reboot"
  elif command -v libcamera-still >/dev/null 2>&1; then
    libcamera-still --list 1 || true
  fi
else
  echo "  Not on Pi, skipping raspi-config camera enable"
fi

# --- 4. Python venv + pip ---
echo "[4/8] Setting up Python venv..."
PY=python3
if [ ! -d "$ROOT/.venv" ]; then $PY -m venv "$ROOT/.venv"; fi
source "$ROOT/.venv/bin/activate"
python -m pip install --upgrade pip wheel setuptools

if [ -f "$ROOT/requirements.txt" ]; then
  echo "  Installing from unified requirements.txt (Pi 3 friendly)..."
  pip install -r "$ROOT/requirements.txt" || {
    echo "  [retry] pip install without optional deps"
    pip install numpy==1.24.3 opencv-python-headless==4.8.1.78 Pillow==10.4.0 Flask==2.3.3 Flask-Cors==4.0.0 PyYAML==6.0.1 pydantic==2.5.3 requests==2.31.0
  }
else
  echo "  [warn] no requirements.txt at root, trying pi_system/requirements.txt"
  pip install -r "$ROOT/pi_system/requirements.txt" || true
fi

# Optional: pre-download models for offline use
mkdir -p "$ROOT/data/models"
if [ ! -f "$ROOT/data/models/tiny.en" ]; then
  echo "  [note] Whisper tiny.en will be downloaded on first run (~75MB) for offline voice"
fi

# --- 5. Data dirs + config ---
echo "[5/8] Creating data dirs & config..."
mkdir -p "$ROOT/data/calibration" "$ROOT/data/room" "$ROOT/data/logs" "$ROOT/data/cache" "$ROOT/data/models"
if [ ! -f "$ROOT/config.yaml" ]; then
  if [ -f "$ROOT/pi_system/config.yaml.example" ]; then
    cp "$ROOT/pi_system/config.yaml.example" "$ROOT/config.yaml"
  elif [ -f "$ROOT/config.yaml.example" ]; then
    cp "$ROOT/config.yaml.example" "$ROOT/config.yaml"
  else
    cat > "$ROOT/config.yaml" <<'YAML'
system:
  room_size_ft: [11, 11]
  projector_resolution: [1920, 1080]
  camera_resolution: [1640, 1232]
  fps: 15
paths:
  calibration_file: "data/calibration/homography.npz"
  room_scene_file: "data/room/room_model.json"
  logs: "data/logs"
smart_plug:
  driver: "mock"
  host: ""
voice:
  mode: "meta_bridge"
  stt_engine: "faster_whisper"
  whisper_model: "tiny.en"
web_ui:
  enabled: true
  port: 8080
  bind: "0.0.0.0"
YAML
  fi
  echo "  Created $ROOT/config.yaml - EDIT smart_plug.host if you have real plug"
fi

# Link submodules to root for python imports (reusable)
for mod in calibration room_understanding lamp_discovery sprite_projector pi_system; do
  if [ -d "$ROOT/$mod" ] && [ ! -e "$ROOT/$mod/__init__.py" ]; then touch "$ROOT/$mod/__init__.py" || true; fi
done

# --- 6. systemd service ---
echo "[6/8] Setting up systemd service..."
SERVICE_SRC="$ROOT/systemd/sprite-projector.service"
if [ ! -f "$SERVICE_SRC" ]; then SERVICE_SRC="$ROOT/pi_system/systemd/sprite-projector.service"; fi
if [ -f "$SERVICE_SRC" ]; then
  # Patch service file to use current user/path (not hardcoded pi)
  USER_NOW=$(whoami)
  SERVICE_TMP="/tmp/sprite-projector.service"
  sed -e "s|User=pi|User=$USER_NOW|g" -e "s|/home/pi/sprite-projector|$ROOT|g" "$SERVICE_SRC" > "$SERVICE_TMP"
  # Ensure ExecStart points to venv python
  if ! grep -q ".venv" "$SERVICE_TMP"; then
    # fallback rewrite
    cat > "$SERVICE_TMP" <<UNIT
[Unit]
Description=Sprite Projector - Playful Lamp Friend
After=network.target graphical.target
Wants=graphical.target

[Service]
Type=simple
User=$USER_NOW
WorkingDirectory=$ROOT
Environment=DISPLAY=:0
Environment=XAUTHORITY=/home/$USER_NOW/.Xauthority
ExecStart=$ROOT/.venv/bin/python $ROOT/pi_system/src/main.py --config $ROOT/config.yaml
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=graphical.target
UNIT
  fi
  sudo cp "$SERVICE_TMP" /etc/systemd/system/sprite-projector.service
  sudo systemctl daemon-reload
  echo "  -> systemd installed (not started yet). Start after calibration: sudo systemctl enable --now sprite-projector"
else
  echo "  [warn] no service file found, skipping"
fi

# --- 7. Chromium kiosk autostart for /projection ---
echo "[7/8] Setting up Chromium kiosk autostart for projector..."
AUTOSTART_DIR="$HOME/.config/autostart"
mkdir -p "$AUTOSTART_DIR"
KPORT=$(grep -A2 web_ui "$ROOT/config.yaml" 2>/dev/null | grep port | head -1 | awk '{print $2}' || echo 8080)
KPORT=${KPORT:-8080}
cat > "$AUTOSTART_DIR/sprite-projector-kiosk.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Sprite Projector Kiosk
Exec=sh -c 'sleep 5; chromium-browser --noerrdialogs --disable-infobars --kiosk --app=http://localhost:${KPORT}/projection --check-for-update-interval=31536000'
Hidden=false
X-GNOME-Autostart-enabled=true
DESKTOP

# LXDE autostart fallback (Raspbian Lite with desktop)
LX_AUTOSTART="$HOME/.config/lxsession/LXDE-pi/autostart"
if [ -d "$(dirname "$LX_AUTOSTART")" ]; then
  mkdir -p "$(dirname "$LX_AUTOSTART")"
  touch "$LX_AUTOSTART"
  grep -q "sprite-projector" "$LX_AUTOSTART" || {
    echo "@chromium-browser --noerrdialogs --disable-infobars --kiosk http://localhost:${KPORT}/projection" >> "$LX_AUTOSTART"
    echo "@unclutter -idle 0.1 -root" >> "$LX_AUTOSTART"
    echo "@xset s off" >> "$LX_AUTOSTART"
    echo "@xset -dpms" >> "$LX_AUTOSTART"
    echo "@xset s noblank" >> "$LX_AUTOSTART"
  }
fi

# Also disable screensaver via xset now if display exists
if [ -n "$DISPLAY" ]; then
  xset s off || true
  xset -dpms || true
  xset s noblank || true
fi

# --- 8. Offline cache note ---
echo "[8/8] Finalizing..."
echo "  Data dirs:"
ls -R "$ROOT/data" | head -n 40
echo ""
echo "[Sprite] Install complete."
echo ""
echo "Next steps:"
echo "  1. (If on Pi) sudo reboot  # to apply HDMI + camera changes"
echo "  2. Edit $ROOT/config.yaml - set smart_plug.driver/host"
echo "  3. Run calibration: $ROOT/.venv/bin/python $ROOT/calibrate.py --full"
echo "  4. Test: $ROOT/.venv/bin/python $ROOT/pi_system/src/main.py --config $ROOT/config.yaml"
echo "  5. Enable service: sudo systemctl enable --now sprite-projector"
echo "  6. Open: http://pi.local:$KPORT  (or http://\$(hostname -I | awk '{print \$1}'):$KPORT) to see controls"
echo "  7. Projector kiosk will auto-open http://localhost:$KPORT/projection on Pi desktop login"
echo ""
echo "Offline use: after first run, pip cache at $ROOT/.venv and models in $ROOT/data/models"
echo "Re-run ./install.sh anytime to update after design changes (idempotent)."
