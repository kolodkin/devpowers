#!/usr/bin/env python3
"""Generate a soft, royalty-free background pad (warm chords + gentle pulse) as a WAV.

Usage: python3 make_music.py -d 45 -o music.wav [--bpm 96] [--mood calm|bright]
"""
import argparse, wave
import numpy as np

SR = 44100
NOTE = lambda m: 440.0 * 2 ** ((m - 69) / 12)

PROGRESSIONS = {
    # MIDI chords (I–vi–IV–V style, voiced low and open)
    "calm":   [[48, 55, 64, 71], [45, 52, 60, 67], [41, 48, 57, 64], [43, 50, 59, 62]],
    "bright": [[50, 57, 66, 69], [47, 54, 62, 66], [43, 50, 59, 62], [45, 52, 61, 64]],
}


def voice(freq, n, detune=0.003):
    t = np.arange(n) / SR
    s = sum(np.sin(2 * np.pi * freq * (1 + d) * t) for d in (-detune, 0, detune)) / 3
    s += 0.25 * np.sin(2 * np.pi * freq * 2 * t)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-d", "--duration", type=float, default=30)
    ap.add_argument("-o", "--output", default="music.wav")
    ap.add_argument("--bpm", type=float, default=92)
    ap.add_argument("--mood", choices=list(PROGRESSIONS), default="calm")
    a = ap.parse_args()

    chords = PROGRESSIONS[a.mood]
    bar = 4 * 60 / a.bpm
    n_bar = int(bar * SR)
    total = int(a.duration * SR)
    out = np.zeros(total + n_bar)
    xf = int(0.4 * SR)
    env = np.ones(n_bar + xf)
    env[:xf] = np.linspace(0, 1, xf)
    env[-xf:] = np.linspace(1, 0, xf)

    i = 0
    pos = 0
    while pos < total:
        ch = chords[i % len(chords)]
        seg = sum(voice(NOTE(m), n_bar + xf) for m in ch) / len(ch)
        # soft 8th-note pulse on the root, an octave up
        t = np.arange(n_bar + xf) / SR
        beat = 60 / a.bpm / 2
        pulse_env = np.exp(-((t % beat) / 0.09))
        seg = 0.8 * seg + 0.18 * pulse_env * np.sin(2 * np.pi * NOTE(ch[0] + 24) * t)
        end = min(pos + n_bar + xf, len(out))
        out[pos:end] += (seg * env)[: end - pos]
        pos += n_bar
        i += 1

    out = out[:total]
    # simple one-pole lowpass for warmth
    alpha = 0.18
    y = np.empty_like(out)
    acc = 0.0
    for k in range(len(out)):
        acc += alpha * (out[k] - acc)
        y[k] = acc
    y /= np.max(np.abs(y)) + 1e-9
    y *= 0.8
    stereo = np.stack([y, np.roll(y, int(0.012 * SR))], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(a.output, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(a.output)


if __name__ == "__main__":
    main()
