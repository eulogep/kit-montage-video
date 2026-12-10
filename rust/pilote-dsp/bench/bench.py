"""Banc du pilote Rust (protocole : docs/RUST.md §1). 1 échauffement + N mesures par variante ; médiane, P95 (rang
le plus proche), RSS de crête (/usr/bin/time -l) ; exactitude = comparaison des échantillons PCM à la référence.
usage : python bench.py <dossier-sortie> [N]"""
import hashlib, json, math, statistics, subprocess, sys, time, wave, array
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PY = str(Path.home() / ".claude/wms-venv/bin/python")
RUST = str(ROOT / "rust/pilote-dsp/target/release/vk-pilote-dsp")
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
N = int(sys.argv[2]) if len(sys.argv) > 2 else 7

CHARGES = {
    "24s": [{"debut": 0, "duree": 7.75, "humeur": "ludique"}, {"debut": 7.75, "duree": 7.25, "humeur": "grave"},
            {"debut": 15.0, "duree": 9.0, "humeur": "tic-tac"}],
    "5min": [{"debut": 20.0 * k, "duree": 20.0, "humeur": ("ludique", "grave", "tic-tac")[k % 3]} for k in range(15)],
}


def cmds(name, seg_json, segs, wav):
    spec = ",".join(f"{s['debut']}:{s['duree']}:{s['humeur']}" for s in segs)
    return {"python": [PY, "-m", "video_kit.sfx", "musique", str(wav), "--segments", str(seg_json)],
            "python-optimise": [PY, str(ROOT / "rust/pilote-dsp/bench/musique_opt.py"), str(wav), str(seg_json)],
            "rust": [RUST, "musique", str(wav), spec]}[name]


def run(cmd):
    t0 = time.perf_counter()
    p = subprocess.run(["/usr/bin/time", "-l"] + cmd, cwd=ROOT / "tools", capture_output=True, text=True,
                       env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin:/opt/homebrew/bin"})
    dt = time.perf_counter() - t0
    if p.returncode:
        raise SystemExit(p.stderr[-800:])
    rss = next(int(l.split()[0]) for l in p.stderr.splitlines() if "maximum resident set size" in l)
    return dt, rss


def pcm(path):
    with wave.open(str(path)) as w:
        a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
    return a


res = {"protocole": "docs/RUST.md §1", "repetitions": N, "charges": {}}
for charge, segs in CHARGES.items():
    sj = out / f"segments-{charge}.json"; sj.write_text(json.dumps(segs))
    r = {}
    for v in ("python", "python-optimise", "rust"):
        wav = out / f"{charge}-{v}.wav"
        run(cmds(v, sj, segs, wav))                                   # échauffement (exclu)
        ts, rs = [], []
        for _ in range(N):
            dt, rss = run(cmds(v, sj, segs, wav)); ts.append(dt); rs.append(rss)
        ts.sort()
        r[v] = {"mediane_s": round(statistics.median(ts), 4), "p95_s": round(ts[max(0, math.ceil(0.95 * N) - 1)], 4),
                "min_s": round(ts[0], 4), "rss_max_mo": round(max(rs) / 1e6, 1),
                "sha256": hashlib.sha256(wav.read_bytes()).hexdigest()[:16]}
        print(charge, v, r[v], flush=True)
    ref = pcm(out / f"{charge}-python.wav")
    for v in ("python-optimise", "rust"):
        x = pcm(out / f"{charge}-{v}.wav")
        r[v]["echantillons_differents"] = sum(1 for a, b in zip(ref, x) if a != b) + abs(len(ref) - len(x))
        r[v]["ecart_max_lsb"] = max((abs(a - b) for a, b in zip(ref, x)), default=0)
        r[v]["identique_octets"] = r[v]["sha256"] == r["python"]["sha256"]
        r[v]["gain_vs_python"] = round(1 - r[v]["mediane_s"] / r["python"]["mediane_s"], 3)
    best_py = min(r["python"]["mediane_s"], r["python-optimise"]["mediane_s"])
    r["rust"]["gain_vs_meilleur_python"] = round(1 - r["rust"]["mediane_s"] / best_py, 3)
    res["charges"][charge] = r
(out / "resultats.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
print(json.dumps({c: {v: {k: x[k] for k in x if k in ("mediane_s", "p95_s", "rss_max_mo", "identique_octets", "ecart_max_lsb", "gain_vs_python", "gain_vs_meilleur_python")} for v, x in r.items()} for c, r in res["charges"].items()}, indent=1))
