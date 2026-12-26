#!/bin/sh
# Render scripts/announce/phrases.txt to local/announce/wav/ for scripts/announce.sh, in Docker with no network.
# Run it on a PC with internet (it fetches the voice once), then copy local/announce/wav/ to the in-car laptop
# (rsync -a --delete, so recordings of removed lines go too).
# Voice: Piper en_GB alba (medium), 63 MB, trained on CC BY 4.0 recordings (https://datashare.ed.ac.uk/handle/10283/3270).
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/local/announce
VOICE=en_GB-alba-medium.onnx
URL=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alba/medium
SUM=1f9da809b6da1ef4190bb5dd6cce4f4af803274539e9cf9e0693085150bac3d7
CONFIG_SUM=ed4b1f015a8aae5eb26d4bdeed7b712c660f5698a0dd954aa6df9c8be60b900b

check() { printf '%s  %s\n' "$2" "$OUT/model/$1" | sha256sum -c --status 2>/dev/null; }
fetch() {
  check "$1" "$2" && return 0
  curl -fL --retry 2 --connect-timeout 20 --speed-limit 1000 --speed-time 60 -o "$OUT/model/$1" "$URL/$1"
  check "$1" "$2" || { echo "checksum mismatch: $OUT/model/$1" >&2; exit 1; }
}
mkdir -p "$OUT/model" "$OUT/wav"
fetch "$VOICE" "$SUM"
fetch "$VOICE.json" "$CONFIG_SUM"
docker build -q -t p4announce:local "$ROOT/scripts/announce" >/dev/null
exec docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$ROOT/scripts/announce":/s:ro \
  -v "$ROOT/scripts/prompts":/q:ro -v "$OUT/model":/m:ro -v "$OUT/wav":/o p4announce:local \
  sh -ec "python /s/render.py /s/phrases.txt /m/$VOICE /o; python /q/louder.py /o"
