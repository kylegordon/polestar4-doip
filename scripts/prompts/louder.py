"""Make every recording louder for a small speaker: low cut, compression, look-ahead limiter. Never above PEAK, so no clipping."""
import pathlib
import sys
import wave

import numpy as np

PEAK, RATIO, DRIVE = 0.97, 4, 2.2


def box(x, n):
    return np.convolve(np.pad(x, (n // 2, n - 1 - n // 2), "edge"), np.ones(n) / n, "valid")


def aweight(x, rate):
    f2 = np.fft.rfftfreq(len(x), 1 / rate) ** 2
    g = 1.2589 * 12194**2 * f2**2 / ((f2 + 20.6**2) * np.sqrt((f2 + 107.7**2) * (f2 + 737.9**2)) * (f2 + 12194**2))
    p = np.fft.irfft(np.fft.rfft(x) * g, len(x)) ** 2
    return 10 * np.log10(box(p, int(rate * 0.4)).max())


def louder(x, rate):
    n = len(x)
    spec = np.fft.rfft(np.pad(x, (0, rate // 2)))
    f = np.fft.rfftfreq(n + rate // 2, 1 / rate)
    x = np.fft.irfft(spec * f**4 / (f**4 + 180.0**4), n + rate // 2)[:n]          # below 180 Hz the speaker gives nothing
    env = np.sqrt(box(x * x, int(rate * 0.03)) + 1e-12)
    ref = env.max()
    gain = np.minimum((np.maximum(env, 1e-9) / ref) ** (1 / RATIO - 1), 4.0)      # at most +12 dB
    gain *= np.clip(env / (ref * 0.02), 0, 1)                                    # leave the silence quiet
    x = x * box(gain, int(rate * 0.01))
    x *= DRIVE * PEAK / abs(x).max()
    w = int(rate * 0.004) | 1
    pk = np.lib.stride_tricks.sliding_window_view(np.pad(abs(x), w - 1), 2 * w - 1).max(1)
    x = x * box(np.minimum(1, PEAK / np.maximum(pk, 1e-9)), w)
    fade = int(rate * 0.003)
    x[:fade] *= np.linspace(0, 1, fade)
    x[-fade:] *= np.linspace(1, 0, fade)
    return x


for p in sorted(pathlib.Path(sys.argv[1]).glob("*.wav")):
    with wave.open(str(p)) as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
    y = louder(x, rate)
    assert abs(y).max() <= PEAK + 0.005 and len(y) == len(x), p.name
    print("%+5.1f dB  peak %.2f -> %.2f  %4.2f s  %s" % (aweight(y, rate) - aweight(x, rate), abs(x).max(), abs(y).max(), len(y) / rate, p.stem))
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((y * 32767).astype("<i2").tobytes())
