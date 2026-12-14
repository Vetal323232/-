# -*- coding: utf-8 -*-
"""Builds the soundtrack: cleaned voice + synthesized music box 'Jingle Bells' + sound effects."""
import subprocess, math, os
import numpy as np
from config import *

SR = 48000
FF_LEN = (FF_E - FF_S) / FF_K
def s2u(s):
    if s <= FF_S: return T0 + s
    if s <= FF_E: return T0 + FF_S + (s - FF_S) / FF_K
    return T0 + FF_S + FF_LEN + (s - FF_E)
U_OUT = s2u(OUT_SRC)
TOTAL = U_OUT + OUTRO
N = int(TOTAL * SR) + SR
rng = np.random.default_rng(1)
os.makedirs("build", exist_ok=True)

# ------------------------------------------------------------------ voice
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", SRC, "-vn", "-af",
                "highpass=f=90,lowpass=f=11000,afftdn=nr=14:nf=-32,"
                "acompressor=threshold=-22dB:ratio=3:attack=5:release=150:makeup=2,"
                "loudnorm=I=-15:TP=-2:LRA=8",
                "-ar", str(SR), "-ac", "2", "-f", "f32le", "build/voice.raw"], check=True)
v = np.fromfile("build/voice.raw", np.float32).reshape(-1, 2)

def fade(x, fi, fo):
    x = x.copy(); a = int(fi * SR); b = int(fo * SR)
    if a: x[:a] *= np.linspace(0, 1, a)[:, None]
    if b: x[-b:] *= np.linspace(1, 0, b)[:, None]
    return x

voice = np.zeros((N, 2), np.float32)
def place(buf, seg, u):
    i = int(u * SR); j = min(len(buf), i + len(seg)); buf[i:j] += seg[:j - i]
place(voice, fade(v[:int(FF_S * SR)], 0.01, 0.08), T0)
place(voice, fade(v[int(FF_E * SR):int((OUT_SRC + TR + 0.3) * SR)], 0.08, 0.6), s2u(FF_E))

# ------------------------------------------------------------------ instruments
def midi(n): return 440.0 * 2 ** ((n - 69) / 12)
def musicbox(f, dur, amp):
    t = np.arange(int(dur * SR)) / SR
    out = np.zeros_like(t)
    for ratio, a, dec in ((1, 1, 2.2), (2, 0.35, 4), (3, 0.12, 7), (4.17, 0.08, 10), (5.43, 0.05, 14)):
        if f * ratio < 16000:
            out += a * np.sin(2 * np.pi * f * ratio * t + rng.uniform(0, 6)) * np.exp(-dec * t)
    out *= np.minimum(1, t / 0.003)
    return out * amp
def bass(f, dur, amp):
    t = np.arange(int(dur * SR)) / SR
    o = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t) * np.exp(-6 * t)
    return o * np.exp(-1.6 * t) * np.minimum(1, t / 0.01) * amp
def pad(fs, dur, amp):
    t = np.arange(int(dur * SR)) / SR
    o = sum(np.sin(2 * np.pi * f * t) + 0.15 * np.sin(2 * np.pi * 2 * f * t + 1) for f in fs)
    env = np.minimum(1, t / 0.4) * np.minimum(1, (dur - t) / 0.4)
    return o * env * amp
def bell_hit(amp, dur=0.25):
    t = np.arange(int(dur * SR)) / SR
    o = np.zeros_like(t)
    for _ in range(6):
        o += np.sin(2 * np.pi * rng.uniform(4500, 9500) * t + rng.uniform(0, 6)) * np.exp(-rng.uniform(18, 35) * t)
    n = rng.standard_normal(len(t)); n = np.diff(n, prepend=0)
    o += 0.5 * n * np.exp(-40 * t)
    return o * amp * 0.12

def to_stereo(x, pan=0.0):
    l = math.cos((pan + 1) * math.pi / 4); r = math.sin((pan + 1) * math.pi / 4)
    return np.stack([x * l, x * r], 1).astype(np.float32)

# ------------------------------------------------------------------ Jingle Bells (public domain, J. Pierpont 1857)
E, F_, G, C, D = 76, 77, 79, 72, 74
MEL = [(E,1),(E,1),(E,2), (E,1),(E,1),(E,2), (E,1),(G,1),(C,1.5),(D,.5), (E,4),
       (F_,1),(F_,1),(F_,1.5),(F_,.5), (F_,1),(E,1),(E,1),(E,.5),(E,.5), (E,1),(D,1),(D,1),(E,1), (D,2),(G,2),
       (E,1),(E,1),(E,2), (E,1),(E,1),(E,2), (E,1),(G,1),(C,1.5),(D,.5), (E,4),
       (F_,1),(F_,1),(F_,1),(F_,1), (F_,1),(E,1),(E,1),(E,.5),(E,.5), (G,1),(G,1),(F_,1),(D,1), (C,4)]
CH = {"C": [48, [60, 64, 67]], "F": [53, [60, 65, 69]], "D7": [50, [62, 66, 72]], "G7": [43, [59, 65, 67]]}
BARS = ["C", "C", "C", "C", "F", "C", "D7", "G7", "C", "C", "C", "C", "F", "C", "G7", "C"]

music = np.zeros((N, 2), np.float32)
BEATS = 128
bpm = BEATS / (TOTAL - 1.2) * 60
spb = 60 / bpm
for rep in range(2):
    base = rep * 64
    t = base
    for n, d in MEL:
        u = t * spb
        place(music, to_stereo(musicbox(midi(n), min(3, d * spb + 1.5), 0.22), -0.15), u)
        if rep == 1:
            place(music, to_stereo(musicbox(midi(n + 12), min(2, d * spb + 1), 0.07), 0.35), u)
        t += d
    for b, ch in enumerate(BARS):
        u = (base + b * 4) * spb
        root, notes = CH[ch]
        place(music, to_stereo(bass(midi(root - 12), 2 * spb + 0.4, 0.3)), u)
        place(music, to_stereo(bass(midi(root - 5), 2 * spb + 0.4, 0.22)), u + 2 * spb)
        place(music, to_stereo(pad([midi(x) for x in notes], 4 * spb + 0.3, 0.025), 0.1), u)
        # music-box arpeggio on the off-beats
        for k in range(4):
            place(music, to_stereo(musicbox(midi(notes[k % 3] + 12), 1.0, 0.05), 0.4), u + (k + 0.5) * spb)
    # sleigh bells
    for k in range(64 * 2):
        if rep == 0 and k < 16: continue
        u = (base + k * 0.5) * spb
        place(music, to_stereo(bell_hit(1.0 if k % 2 == 0 else 0.6), 0.5), u)
# final chord ring
place(music, to_stereo(sum(musicbox(midi(x), 3.0, 0.12) for x in (72, 76, 79, 84))), BEATS * spb)

# ------------------------------------------------------------------ sound effects
sfx = np.zeros((N, 2), np.float32)
def whoosh(dur=0.45, amp=0.25, up=True):
    n = int(dur * SR); x = rng.standard_normal(n)
    X = np.fft.rfft(x); fr = np.fft.rfftfreq(n, 1 / SR)
    out = np.zeros(n); segs = 12
    for s in range(segs):
        k = s / (segs - 1); c = 300 * (25 ** (k if up else 1 - k))
        filt = np.exp(-((np.log(fr + 1) - np.log(c)) / 0.5) ** 2)
        part = np.fft.irfft(X * filt, n)
        w = np.exp(-((np.arange(n) / n - k) / 0.12) ** 2)
        out += part * w
    out /= np.abs(out).max() + 1e-9
    env = np.sin(np.pi * np.arange(n) / n) ** 2
    return out * env * amp
def pop(amp=0.35):
    n = int(0.09 * SR); t = np.arange(n) / SR
    f = 1100 * np.exp(-t * 30) + 250
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 35) * amp
def chime(amp=0.25, notes=(84, 88, 91, 96, 100), gap=0.06):
    out = np.zeros(int((gap * len(notes) + 2.0) * SR))
    for i, nn in enumerate(notes):
        s = musicbox(midi(nn), 2.0, amp); a = int(i * gap * SR); out[a:a + len(s)] += s
    return out
def thump(amp=0.5):
    n = int(0.5 * SR); t = np.arange(n) / SR
    o = np.sin(2 * np.pi * (60 + 120 * np.exp(-t * 25)) * t) * np.exp(-t * 9)
    nz = rng.standard_normal(n) * np.exp(-t * 18) * 0.4
    return (o + nz) * amp

place(sfx, to_stereo(chime(0.18, (79, 84, 88, 91)), 0), 0.25)                 # title
place(sfx, to_stereo(whoosh(0.5, 0.2, False)), 0.75)                             # gift falls
place(sfx, to_stereo(thump(0.35)), 0.7 + 0.31)                                   # gift lands
place(sfx, to_stereo(chime(0.14)), 1.05)
place(sfx, to_stereo(pop(0.4)), 2.75)                                             # gift pops
place(sfx, to_stereo(whoosh(0.7, 0.3, True)), T0 - 0.1)                           # iris
for a, b, n, ttl in STEPS[1:]:
    place(sfx, to_stereo(whoosh(0.4, 0.16, True), -0.4), s2u(a) - 0.05)
for a, b, w, ipa, anc, pos in VOCAB:
    place(sfx, to_stereo(pop(0.3), (pos[0] - 540) / 700), s2u(a))
place(sfx, to_stereo(whoosh(0.35, 0.18, True), 0.5), s2u(FF_S) - 0.05)           # fast forward
place(sfx, to_stereo(chime(0.22, (84, 88, 91, 96, 100, 103), 0.05)), s2u(REVEAL))  # ta-da
place(sfx, to_stereo(chime(0.16, (91, 96, 100, 103), 0.05), 0.3), s2u(BEAUTIFUL))
place(sfx, to_stereo(thump(0.4), -0.6), s2u(BYE)); place(sfx, to_stereo(thump(0.4), 0.6), s2u(BYE) + 0.03)
for k in range(40):  # confetti crackle
    place(sfx, to_stereo(bell_hit(0.5, 0.12), rng.uniform(-1, 1)), s2u(BYE) + rng.uniform(0, 0.7))
place(sfx, to_stereo(whoosh(0.8, 0.22, False)), U_OUT)
place(sfx, to_stereo(chime(0.16, (79, 84, 88, 91, 96)), 0), U_OUT + 0.5)

# ------------------------------------------------------------------ reverb
def reverb(x, sec=1.8, wet=0.25):
    n = int(sec * SR); t = np.arange(n) / SR
    out = np.zeros_like(x)
    L = 1 << int(np.ceil(np.log2(len(x) + n)))
    for c in range(2):
        ir = rng.standard_normal(n) * np.exp(-t * 3.5); ir[:int(0.02 * SR)] = 0; ir /= np.sqrt((ir ** 2).sum())
        y = np.fft.irfft(np.fft.rfft(x[:, c], L) * np.fft.rfft(ir, L), L)[:len(x)]
        out[:, c] = y
    return x * (1 - wet) + out * wet * 1.4
music = reverb(music, 2.0, 0.3)
sfx = reverb(sfx, 1.4, 0.2)

# ------------------------------------------------------------------ music gain automation (ducking)
tt = np.arange(N) / SR
g = np.full(N, 0.85)
speech = np.zeros(N, bool)
for ph in SUBS:
    a, b = s2u(ph[0][1]) - 0.25, s2u(ph[-1][2]) + 0.35
    speech[int(a * SR):int(b * SR)] = True
main = (tt >= T0 + 0.6) & (tt < U_OUT)
g[main] = 0.45
g[main & speech] = 0.24
ff = (tt >= s2u(FF_S)) & (tt < s2u(FF_E))
g[ff] = 0.75
# smooth the automation (~150 ms)
k = int(0.15 * SR); ker = np.ones(k) / k
g = np.convolve(np.pad(g, (k, k), mode="edge"), ker, "same")[k:-k]
g *= np.clip((TOTAL - tt) / 1.2, 0, 1)
music *= g[:, None]

m_ = speech[:N]
print("rms voice %.4f music %.4f sfx %.4f (speech)" % (np.sqrt((voice[m_]**2).mean()), np.sqrt(((music*1.1)[m_]**2).mean()), np.sqrt(((sfx*0.9)[m_]**2).mean())))
print("rms music intro %.4f" % np.sqrt(((music*1.1)[:int(3*SR)]**2).mean()))
mix = voice * 1.0 + music * 1.1 + sfx * 0.9
mix[int(TOTAL * SR):] = 0
mix = mix[:int(TOTAL * SR)]
peak = np.abs(mix).max()
mix = np.tanh(mix / peak * 1.1) / np.tanh(1.1) * 0.94
mix.astype(np.float32).tofile("build/mix.raw")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "build/mix.raw",
                "build/mix.wav"], check=True)
print("audio done", TOTAL, "bpm %.1f" % bpm)
