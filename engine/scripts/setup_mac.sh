#!/usr/bin/env bash
# One-time setup on a fresh Mac (Apple Silicon recommended).
set -euo pipefail
cd "$(dirname "$0")/.."

command -v brew >/dev/null || { echo "Install Homebrew first: https://brew.sh"; exit 1; }
command -v ffmpeg >/dev/null || brew install ffmpeg
command -v blender >/dev/null || [ -x /Applications/Blender.app/Contents/MacOS/Blender ] || brew install --cask blender
command -v uv >/dev/null || brew install uv

uv sync
# Warm up: downloads the Kokoro voice model + spaCy English model once (~350 MB).
uv run python -c "from funmathics.tts import speak; speak('Hello! Ready to make math videos.')" 2>/dev/null
# Warm up the 2D explainer narrator (Kyutai Pocket TTS, voice pocket:eve): its own uv env + model, downloaded once.
uv run python -c "from funmathics.tts import speak; speak('Ready to make science videos.', voice='pocket:eve', speed=1.0)"
# Optional, ~4.5 GB: the Qwen3-TTS narrator used by the 3D "space" theme. Uncomment to pre-download.
# uv run python -c "from funmathics.tts import speak; speak('Ready.', voice='qwen:aiden', speed=1.0)"
echo "Setup complete. Try: uv run funmathics explain explainers/why-is-the-sky-blue-2d.yaml --preview --no-send"
