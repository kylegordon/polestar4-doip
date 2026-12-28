"""Render scripts/announce/phrases.txt to sound files: a rising two-note chime, a pause, then the line.

A line that starts with "!" asks the driver to do something: it gets the chime twice.

Runs in the container of scripts/announce-render.sh: render.py PHRASES MODEL OUT_DIR
The chime is made from sine tones here, so it carries no licence.
"""
import pathlib
import re
import sys
import wave

LEAD = 0.0     # seconds of silence first; raise it if the output cuts off the start of the chime
PAUSE = 0.35   # seconds between chime and speech
GAP = 0.15     # seconds between the two chimes of a task
LOUDNESS = 0.08
MAX_SECS = 12  # car-player.sh stops a sound after 14 s, announce.sh stops the player after 15 s


def slug(text):
    """File name of a line; the same rule as slug() in scripts/announce.sh."""
    return re.sub("[^a-z0-9]+", "-", text[:200].lower()).strip("-")


def read_phrases(path):
    lines = [s.strip() for s in pathlib.Path(path).read_text(encoding="utf-8").splitlines()]
    lines = [s for s in lines if s and not s.startswith("#")]
    seen = {}
    for s in lines:
        name = slug(s)
        if not name or not s.isascii() or len(s) > 200:
            raise SystemExit("cannot name a file for: %r" % s)
        if name in seen:
            raise SystemExit("same file name for %r and %r" % (seen[name], s))
        seen[name] = s
    if not seen:
        raise SystemExit("no phrases in %s" % path)
    return seen


def chimes_and_words(line):
    """2 chimes for a task ("! Turn climate off."), 1 for any other line, and the words to say."""
    return (2 if line.startswith("!") else 1), line.lstrip("! ")


def main(phrases, model, out):
    import numpy as np
    from piper_tts import PiperVoice

    names = read_phrases(phrases)
    voice = PiperVoice.load(model)
    rate = voice.config.sample_rate

    def silence(secs):
        return np.zeros(int(rate * secs))

    def tone(freq, decay, secs):
        t = np.arange(int(rate * secs)) / rate
        # Overtones keep the low notes audible on small speakers.
        partials = [(1, 1, 1), (2, 0.6, 0.7), (3, 0.3, 0.45), (4, 0.15, 0.3)]
        a = sum(g * np.sin(2 * np.pi * freq * r * t) * np.exp(-t / (decay * d)) for r, g, d in partials)
        a *= np.minimum(t / 0.006, 1)
        fade = int(rate * 0.05)
        a[-fade:] *= np.linspace(1, 0, fade)
        return a

    def loudness(x):
        """A-weighted level of the loudest 400 ms."""
        f2 = np.fft.rfftfreq(len(x), 1 / rate) ** 2
        gain = 1.2589 * 12194**2 * f2**2 / (
            (f2 + 20.6**2) * np.sqrt((f2 + 107.7**2) * (f2 + 737.9**2)) * (f2 + 12194**2))
        power = np.fft.irfft(np.fft.rfft(x) * gain, len(x)) ** 2
        n = int(rate * 0.4)
        power = np.pad(power, (0, max(0, n - len(power))))
        return np.sqrt(np.convolve(power, np.ones(n) / n, "valid").max())

    def level(x):
        return x * LOUDNESS / loudness(x)

    second = int(rate * 0.2)
    high = tone(392.0, 0.28, 0.8)
    chime = np.zeros(second + len(high))
    low = tone(261.6, 0.2, 0.6)
    chime[:len(low)] += low
    chime[second:] += high
    chime = level(chime)

    folder = pathlib.Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in names.items():
        count, text = chimes_and_words(text)
        chimes = [chime] + [silence(GAP), chime] * (count - 1)
        speech = np.concatenate([c.audio_float_array for c in voice.synthesize(text)]).astype(float)
        if len(speech) < 0.3 * rate or not np.isfinite(speech).all() or abs(speech).max() < 0.01:
            raise SystemExit("the voice made no speech for: %r" % text)
        x = np.concatenate([silence(LEAD), *chimes, silence(PAUSE), level(speech)])
        x *= min(1, 0.95 / abs(x).max())
        if len(x) / rate > MAX_SECS:
            raise SystemExit("longer than %d s: %r" % (MAX_SECS, text))
        tmp = folder / (name + ".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((x * 32767).astype("<i2").tobytes())
        print("%5.2f s  %s.wav" % (len(x) / rate, name))
    # Only once every line has rendered, so a failure never leaves a mix of old and new.
    for name in names:
        (folder / (name + ".tmp")).replace(folder / (name + ".wav"))
    for old in folder.glob("*.wav"):
        if old.stem not in names:
            old.unlink()
            print("removed %s (no longer in the list)" % old.name)


if __name__ == "__main__":
    main(*sys.argv[1:])
