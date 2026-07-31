#!/bin/bash
# Sprite Projector - Pi 3 Setup
# Raspbian Bookworm / Bullseye
set -e

echo "[Sprite] Updating system..."
sudo apt update && sudo apt upgrade -y

echo "[Sprite] Installing system deps..."
sudo apt install -y \
  python3-pip python3-venv python3-opencv \
  libatlas-base-dev libopenjp2-7 \
  libcamera-apps libcamera-dev \
  v4l-utils \
  alsa-utils pulseaudio \
  ffmpeg \
  git

# Create venv
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

# Optional: enable camera legacy stack if needed (Bookworm uses libcamera)
echo "[Sprite] Checking camera..."
if command -v libcamera-hello &> /dev/null; then
  echo "libcamera found. Testing..."
  libcamera-hello --list-cameras || echo "No camera detected yet - check ribbon cable / raspi-config"
else
  echo "Enabling Pi Camera via raspi-config..."
  sudo raspi-config nonint do_camera 0 || true
fi

# HDMI / Projector: force HDMI hotplug
echo "[Sprite] Configuring display..."
if ! grep -q "hdmi_force_hotplug" /boot/config.txt; then
  echo "hdmi_force_hotplug=1" | sudo tee -a /boot/config.txt
  echo "hdmi_group=2" | sudo tee -a /boot/config.txt
  echo "hdmi_mode=82 # 1080p 60Hz - adjust for your cheap projector" | sudo tee -a /boot/config.txt
fi

# Audio for Ray-Ban Meta via Phone -> Pi or BT mic
echo "[Sprite] Audio setup - will use PulseAudio..."
pulseaudio --start || true

# Create data dirs
mkdir -p data/calibration data/room data/logs

# Copy config
if [ ! -f "config.yaml" ]; then
  cp config.yaml.example config.yaml
  echo "Created config.yaml - EDIT IT"
fi

echo ""
echo "[Sprite] Install done."
echo "Next:"
echo "  1. Edit config.yaml (smart plug type, projector resolution)"
echo "  2. ./run.sh  # test"
echo "  3. sudo cp systemd/sprite-projector.service /etc/systemd/system/"
echo "     sudo systemctl enable --now sprite-projector"
