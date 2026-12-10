"""Variante Python optimisée de video_kit.sfx.music (pour le banc seulement) : mêmes formules, même ordre des
opérations flottantes (sortie identique visée), mais constantes sorties des boucles et appels inlinés.
usage : python musique_opt.py <sortie.wav> <segments.json>"""
import array, json, math, sys, wave
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3] / "tools"))
from video_kit.sfx import MOODS, SR


def music(segments, path, fade=1.0):
    sin, exp, pi = math.sin, math.exp, math.pi
    total = max(s["debut"] + s["duree"] for s in segments) + fade
    n = int(total * SR)
    out = [0.0] * n
    for s in segments:
        chords, timbre, bpm, motif = MOODS.get(s["humeur"], MOODS["ludique"])
        beat = 60.0 / bpm
        lo, hi = s["debut"] - fade / 2, s["debut"] + s["duree"] + fade / 2
        a0, a1 = int(max(0, lo) * SR), int(min(total, hi) * SR)
        bar = 4 * beat
        nm = len(motif)
        offs = [pos * beat for pos in motif]
        # par accord : pulsations (2π·f) des notes du motif, calculées dans le même ordre que l'original
        notes = [[(2 * pi * (ch[k % len(ch)] * (2 if k == nm - 1 else 1)), 4 * pi * (ch[k % len(ch)] * (2 if k == nm - 1 else 1)))
                  for k in range(nm)] for ch in chords]
        nappe = [[(2 * pi * f, 2 * pi * f * 1.003) for f in ch] for ch in chords]
        bass = [2 * pi * ch[0] / 2 for ch in chords]
        two_pi = 2 * pi
        for i in range(a0, a1):
            t = i / SR
            env = min(1.0, (t - lo) / fade, (hi - t) / fade)
            if env <= 0:
                continue
            c = int(t / bar) % 4
            if timbre == "nappe":
                sw = 0.5 + 0.5 * sin(two_pi * t / (bar * 2))
                (w1, x1), (w2, x2), (w3, x3) = nappe[c]
                v = (0 + (sin(w1 * t) + 0.5 * sin(x1 * t)) + (sin(w2 * t) + 0.5 * sin(x2 * t))
                     + (sin(w3 * t) + 0.5 * sin(x3 * t))) * (0.10 + 0.05 * sw)
            else:
                tb = t % bar
                v = 0.0
                nc = notes[c]
                for k in range(nm):
                    dt = tb - offs[k]
                    if 0 <= dt < 1.2:
                        w, w4 = nc[k]
                        v += 0.33 * ((sin(w * dt) + 0.3 * sin(w4 * dt)) * exp(-dt * 7))
                v += 0.05 * sin(bass[c] * t)
            out[i] += v * env
    peak = max(1e-9, max(map(abs, out)))
    k = 0.89 / peak if peak > 0.89 else 1.0
    a = array.array("h", [int(max(-1.0, min(1.0, x * k)) * 32767) for x in out])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(a.tobytes())


if __name__ == "__main__":
    music(json.loads(open(sys.argv[2]).read()), sys.argv[1])
