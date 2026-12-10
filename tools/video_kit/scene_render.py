#!/usr/bin/env python3
"""Rendu déterministe image par image d'une scène du runtime P10 (tools/video_kit/scene_runtime/runtime.js).
Autonome (n'importe rien du kit) : tourne avec le Python qui a playwright (voir animation.render_python).

  scene_render.py video  <scene.js> <sortie.mp4> [--module m.js …]   (fps et durée : ceux de VK.scene)
  scene_render.py images <scene.js> <dossier> --instants 1.0,4.5 [--module m.js …]
  scene_render.py check  <scene.js> [--module m.js …] --instants 2.0   (même image rendue deux fois → mêmes pixels)

Garanties : chaque image = VK.renderAt(i / fps), sans horloge ni capture temps réel ; réseau bloqué (seuls les
fichiers locaux déclarés sont lus) ; bouches pilotées par l'enveloppe de chaque piste précalculée ici ; une
provenance <sortie>.provenance.json (empreintes de la scène, des modules, des pistes ; événements ; temps).
"""
import argparse
import array
import asyncio
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

RUNTIME = Path(__file__).with_name("scene_runtime") / "runtime.js"


def find_chrome():
    for c in (os.environ.get("CHROME_PATH"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        if c and Path(c).exists():
            return c
    return None


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def envelope(wav_path: Path, fps: int) -> list:
    """Ouverture de bouche 0–1 par image : RMS sur 1/fps, normalisé au 95e centile, seuil de silence, lissage."""
    with wave.open(str(wav_path), "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise SystemExit(f"{wav_path.name} : PCM 16 bits attendu")
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder == "big":
        a.byteswap()
    mono = a[::ch] if ch > 1 else a
    hop = max(1, int(round(sr / fps)))
    rms = []
    for i in range(0, len(mono), hop):
        seg = mono[i:i + hop]
        rms.append((sum(x * x for x in seg) / max(1, len(seg))) ** 0.5)
    ref = sorted(rms)[int(0.95 * (len(rms) - 1))] if rms else 1.0
    out, prev = [], 0.0
    for r in rms:
        v = min(1.0, r / ref) if ref > 0 else 0.0
        v = 0.0 if v < 0.12 else v
        prev = 0.55 * v + 0.45 * prev
        out.append(round(prev, 3))
    return out


def page_html(modules, scene_js) -> str:
    tags = "".join(f'<script src="{Path(m).resolve().as_uri()}"></script>' for m in [*modules, RUNTIME, scene_js])
    return ("<!doctype html><html><head><meta charset='utf-8'><style>html,body{margin:0;background:#000}"
            "canvas{display:block}</style></head><body><canvas id='vk-canvas' width='1920' height='1080'></canvas>"
            f"{tags}</body></html>")


async def open_scene(p, scene_js: Path, modules):
    exe = find_chrome()
    browser = await (p.chromium.launch(executable_path=exe) if exe else p.chromium.launch())
    page = await browser.new_page(viewport={"width": 1920, "height": 1080})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    allowed = {Path(x).resolve().as_uri() for x in [*modules, RUNTIME, scene_js]}

    async def guard(route):
        url = route.request.url
        if url in allowed or url.startswith("data:") or url == "about:blank":
            await route.continue_()
        else:
            errors.append(f"accès bloqué : {url[:120]}")
            await route.abort()
    await page.route("**/*", guard)
    td = Path(tempfile.mkdtemp(prefix="vk-scene-"))
    html = td / "scene.html"
    html.write_text(page_html(modules, scene_js), encoding="utf-8")
    allowed.add(html.as_uri())
    try:
        await page.goto(html.as_uri())
    finally:
        shutil.rmtree(td, ignore_errors=True)   # scripts déjà chargés : la page HTML n'est plus utile
    info = await page.evaluate("VK.info()")
    if errors:
        raise SystemExit("erreur dans la scène : " + "; ".join(errors))
    return browser, page, info, errors


def _audio_paths(scene_js: Path, info):
    return [(a["id"], float(a["debut"]), (scene_js.parent / a["fichier"]).resolve()) for a in info.get("audio", [])]


async def inject_audio(page, scene_js, info):
    for aid, _, path in _audio_paths(scene_js, info):
        env = envelope(path, int(info["fps"]))
        await page.evaluate("([k, v]) => { VK._env[k] = v; }", [aid, env])


async def cmd_video(a):
    from playwright.async_api import async_playwright
    scene_js, out = Path(a.scene).resolve(), Path(a.sortie).resolve()
    t0 = time.monotonic()
    async with async_playwright() as p:
        browser, page, info, errors = await open_scene(p, scene_js, a.module)
        await inject_audio(page, scene_js, info)
        fps, dur = int(info["fps"]), float(info["duration"])
        n = int(round(dur * fps))
        out.parent.mkdir(parents=True, exist_ok=True)
        silent = out.with_suffix(".video.mp4")
        ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "png",
                               "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                               "-r", str(fps), str(silent)], stdin=subprocess.PIPE)
        frame_hashes = []
        for i in range(n):
            data = await page.evaluate(f"VK.frame({i})")
            png = base64.b64decode(data.split(",", 1)[1])
            if i % fps == 0:
                frame_hashes.append(hashlib.sha256(png).hexdigest()[:16])
            ff.stdin.write(png)
        ff.stdin.close()
        if ff.wait() != 0:
            raise SystemExit("ffmpeg (vidéo) a échoué")
        events = await page.evaluate("VK.events")
        await browser.close()
    t_frames = time.monotonic() - t0
    tracks = _audio_paths(scene_js, info)
    if tracks:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(silent)]
        for _, _, path in tracks:
            cmd += ["-i", str(path)]
        parts = [f"[{k + 1}:a]aresample=48000,adelay={int(d * 1000)}:all=1[a{k}]" for k, (_, d, _) in enumerate(tracks)]
        mixin = "".join(f"[a{k}]" for k in range(len(tracks)))
        flt = ";".join(parts) + f";{mixin}amix=inputs={len(tracks)}:normalize=0,apad,atrim=0:{dur}[mix]"
        cmd += ["-filter_complex", flt, "-map", "0:v", "-map", "[mix]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-ac", "2", "-t", f"{dur}", str(out)]
        if subprocess.run(cmd).returncode != 0:
            raise SystemExit("ffmpeg (mixage) a échoué")
        silent.unlink()
    else:
        silent.replace(out)
    prov = {"schema": "video-kit-scene-rendu/1", "fichier": str(out), "duree_s": dur, "fps": fps, "images": n,
            "rendu": "image par image (déterministe, sans capture temps réel)",
            "scene": {"fichier": scene_js.name, "sha256": sha(scene_js)},
            "runtime_sha256": sha(RUNTIME),
            "modules": [{"fichier": Path(m).name, "sha256": sha(Path(m))} for m in a.module],
            "pistes": [{"id": i, "debut_s": d, "fichier": pth.name, "sha256": sha(pth)} for i, d, pth in tracks],
            "evenements": events, "empreintes_images_1_par_seconde": frame_hashes,
            "temps_rendu_s": round(time.monotonic() - t0, 2), "temps_images_s": round(t_frames, 2),
            "sortie_sha256": sha(out)}
    Path(str(out) + ".provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
    print(f"RENDU {out} ({n} images, {prov['temps_rendu_s']} s)")


async def cmd_images(a, check=False):
    from playwright.async_api import async_playwright
    scene_js = Path(a.scene).resolve()
    inst = [float(x) for x in a.instants.split(",") if x.strip()]
    async with async_playwright() as p:
        browser, page, info, _ = await open_scene(p, scene_js, a.module)
        await inject_audio(page, scene_js, info)
        fps = int(info["fps"])
        res = {}
        for t in inst:
            i = int(round(t * fps))
            png1 = base64.b64decode((await page.evaluate(f"VK.frame({i})")).split(",", 1)[1])
            if check:
                await page.evaluate(f"VK.frame({max(0, i - 7)})")       # état intermédiaire différent
                png2 = base64.b64decode((await page.evaluate(f"VK.frame({i})")).split(",", 1)[1])
                res[str(t)] = hashlib.sha256(png1).hexdigest() == hashlib.sha256(png2).hexdigest()
            else:
                d = Path(a.dossier)
                d.mkdir(parents=True, exist_ok=True)
                (d / f"t{t:06.2f}.png").write_bytes(png1)
                res[str(t)] = str(d / f"t{t:06.2f}.png")
        await browser.close()
    print(json.dumps({"deterministe" if check else "images": res}, ensure_ascii=False))
    if check and not all(res.values()):
        raise SystemExit(1)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name in ("video", "images", "check"):
        x = sp.add_parser(name)
        x.add_argument("scene")
        if name == "video":
            x.add_argument("sortie")
        if name == "images":
            x.add_argument("dossier")
        if name != "video":
            x.add_argument("--instants", required=True)
        x.add_argument("--module", action="append", default=[])
    a = ap.parse_args()
    if a.cmd == "video":
        asyncio.run(cmd_video(a))
    else:
        asyncio.run(cmd_images(a, check=a.cmd == "check"))


if __name__ == "__main__":
    main()
