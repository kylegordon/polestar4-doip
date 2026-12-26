#!/bin/bash
# Record the lines of scripts/prompts/*.steps plus "Now." and "Release." into local/prompts/wav (Docker, no network).
# Uses the voice, model and image of scripts/announce-render.sh: run that once first. "now" and "release" lose the chime and
# pause at their start, so the word comes at the mark. louder.py then makes every line louder.
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd); H=$R/local/prompts; mkdir -p "$H/wav"
{ echo "Now."; echo "Release."; echo "No change seen."; echo "This is a sound test."; grep -hvE '^[[:space:]]*(#|$|repeat |end[[:space:]]*$)' "$R"/scripts/prompts/*.steps | sed -E 's/[[:space:]]*\|.*//' | sort -u; } | awk '!s[$0]++' >"$H/lines.txt"
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$R/scripts/announce":/s:ro -v "$R/scripts/prompts":/q:ro \
  -v "$R/local/announce/model":/m:ro -v "$H":/p p4announce:local sh -c 'python /s/render.py /p/lines.txt /m/en_GB-alba-medium.onnx /p/wav && python - <<PY
import sys, wave
import numpy as np
sys.path.insert(0, "/s")
import render
for n in ("now", "release"):
    p = "/p/wav/%s.wav" % n
    w = wave.open(p); rate = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), "<i2")
    w.close()
    x = x[int(rate * (render.LEAD + 1.0 + render.PAUSE)):]      # chime() is 0.2 + 0.8 s
    loud = np.flatnonzero(abs(x.astype(int)) > 0.03 * abs(x.astype(int)).max())
    x = x[max(0, loud[0] - int(0.01 * rate)):]
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(x.tobytes())
    print("%s without chime: %.2f s, peak %d" % (n, len(x) / rate, abs(x.astype(int)).max()))
PY
python /q/louder.py /p/wav'
