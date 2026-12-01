#!/usr/bin/env bash
# Rebuild Porchlight on a fresh Raspberry Pi OS (trixie) card.
# Code lives in ~/porchlight (copied from the laptop with deploy.sh).
#
#   bash setup_pi.sh venv     # no sudo: ~/porchlight/.venv, packages, models
#   bash setup_pi.sh system   # asks for the sudo password once: SPI, I2C,
#                             # PortAudio, MQTT broker package, screen service
#   sudo reboot               # after "system", so SPI and I2C come up
set -euo pipefail
APP="$HOME/porchlight"
VENV="$APP/.venv"
MODELS="$APP/models"

case "${1:-}" in
venv)
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q -U pip
  # CPU-only PyTorch first (ultralytics needs it); the default wheel pulls
  # gigabytes of NVIDIA libraries that are useless on a Pi.
  "$VENV/bin/pip" install --index-url https://download.pytorch.org/whl/cpu torch torchvision
  "$VENV/bin/pip" install -r "$APP/requirements-pi.txt"
  "$VENV/bin/pip" freeze > "$APP/requirements-pi.lock"
  mkdir -p "$MODELS"
  # Speech models (kept out of git): Piper voice, Silero VAD, Whisper tiny.en.
  ( cd "$MODELS" && "$VENV/bin/python" -m piper.download_voices en_US-lessac-medium )
  [ -f "$MODELS/silero_vad.onnx" ] || curl -fsSL -o "$MODELS/silero_vad.onnx" \
    https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx
  "$VENV/bin/python" -c "from faster_whisper import WhisperModel; WhisperModel('tiny.en', device='cpu', compute_type='int8')"
  # Vision models: MediaPipe hand landmarker, YOLO26n exported to NCNN (as in Lab 5).
  [ -f "$MODELS/hand_landmarker.task" ] || curl -fsSL -o "$MODELS/hand_landmarker.task" \
    https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
  [ -d "$MODELS/yolo26n_ncnn_model" ] || ( cd "$MODELS" && "$VENV/bin/python" -c \
    "from ultralytics import YOLO; YOLO('yolo26n.pt').export(format='ncnn', imgsz=320)" )
  echo "venv ready: $VENV"
  ;;
system)
  sudo raspi-config nonint do_spi 0
  sudo raspi-config nonint do_i2c 0
  sudo apt-get update
  sudo apt-get install -y libportaudio2 mosquitto mosquitto-clients
  sudo install -m 644 "$APP/porchlight-screen.service" /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable porchlight-screen.service
  echo "Done. Reboot now with: sudo reboot"
  ;;
*)
  echo "usage: bash setup_pi.sh venv|system" >&2
  exit 2
  ;;
esac
