# Example kiosk launch for Pi 3 Raspbian
# Run on boot via crontab or systemd

# 1) start calibration service if not already
# python3 src/calibration/service.py &

# 2) start room understanding watcher
# python3 src/room/watcher.py --out ../sprite_projector/room_model.json &

# 3) start projector server (serves sprite_projector)
cd ~/workspace/goals/projected-sprite-lamp-friend/files/sprite_projector
python3 server.py &
SERVER_PID=$!

# 4) wait for server + optional chromium kiosk
sleep 2
# If display :0 and chromium available
if command -v chromium-browser >/dev/null; then
  chromium-browser --kiosk --noerrdialogs --disable-infobars --disable-features=Translate --autoplay-policy=no-user-gesture-required http://localhost:8000?debug  &
fi

wait $SERVER_PID
