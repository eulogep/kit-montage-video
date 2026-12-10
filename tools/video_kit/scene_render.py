#!/usr/bin/env python3
"""Rendu déterministe image par image d'une scène du runtime P10 (tools/video_kit/scene_runtime/runtime.js).
Autonome (n'importe rien du kit) : tourne avec le Python qui a playwright (voir animation.render_python).

  scene_render.py video  <scene.js> <sortie.mp4> [--module m.js …] [--workers N] [--sons dossier]
                         (fps et durée : ceux de VK.scene ; --image jpeg : transfert plus léger)
  scene_render.py images <scene.js> <dossier> --instants 1.0,4.5 [--module m.js …]
  scene_render.py check  <scene.js> [--module m.js …] --instants 2.0   (même image rendue deux fois → mêmes pixels)
  scene_render.py spatial <scene.js> [--module m.js …] [--pas 0.25 | --instants …] [--json] [--sortie r.json] [--releves]
                         (intelligence spatiale : boîtes à l'écran après caméra → spatial.analyze ; code 1 = critique)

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
    if errors:      # une erreur au chargement d'un script : la dire telle quelle (et non « VK.info » qui échoue ensuite)
        raise SystemExit("erreur dans la scène : " + "; ".join(errors))
    info = await page.evaluate("VK.info()")
    if errors:
        raise SystemExit("erreur dans la scène : " + "; ".join(errors))
    return browser, page, info, errors


def _audio_paths(scene_js: Path, info):
    """(id, début, chemin, spec) : `gain` (dB), `musique` (atténuée sous les voix, sans bouche), `bouche` (False =
    pas d'enveloppe de bouche, ex. ambiance)."""
    return [(a["id"], float(a["debut"]), (scene_js.parent / a["fichier"]).resolve(), a) for a in info.get("audio", [])]


async def inject_audio(page, scene_js, info):
    for aid, _, path, spec in _audio_paths(scene_js, info):
        if spec.get("bouche", True) and not spec.get("musique"):
            env = envelope(path, int(info["fps"]))
            await page.evaluate("([k, v]) => { VK._env[k] = v; }", [aid, env])


def _decode(data: str) -> bytes:
    return base64.b64decode(data.split(",", 1)[1])


async def _worker(p, scene_js, modules, frames, fps, fmt, quality, slots, ready):
    """Rend les images `frames` (entrelacées entre navigateurs) dans son propre navigateur ; dépose chaque image
    dans `slots` pour l'unique encodeur, qui les écrit dans l'ordre (sortie identique quel que soit le parallélisme)."""
    browser, page, info, _ = await open_scene(p, scene_js, modules)
    await inject_audio(page, scene_js, info)
    js = "VK.frame({i})" if fmt == "png" else "VK.frame({i}, 'image/jpeg', " + str(quality) + ")"
    for i in frames:
        slots[i] = _decode(await page.evaluate(js.format(i=i)))
        ready.set()
    events = await page.evaluate("VK.events")
    cues = await page.evaluate("VK.cues || []")
    await browser.close()
    return events, cues


async def _writer(n, fps, fmt, path, slots, ready):
    codec = "png" if fmt == "png" else "mjpeg"
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(fps), "-c:v", codec,
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                           "-r", str(fps), str(path)], stdin=subprocess.PIPE)
    hashes = []
    loop = asyncio.get_running_loop()
    try:
        for i in range(n):
            while i not in slots:
                ready.clear()
                await ready.wait()
            img = slots.pop(i)
            if i % fps == 0:
                hashes.append(hashlib.sha256(img).hexdigest()[:16])
            await loop.run_in_executor(None, ff.stdin.write, img)
    except BaseException:
        ff.kill()                     # un navigateur a échoué : ne jamais laisser ffmpeg attendre une image
        raise
    ff.stdin.close()
    if await loop.run_in_executor(None, ff.wait) != 0:
        raise SystemExit("ffmpeg (vidéo) a échoué")
    return hashes


def _dedupe(items, keys):
    seen, out = set(), []
    for x in sorted(items, key=lambda e: tuple(str(e.get(k)) for k in keys)):
        k = tuple(x.get(k) for k in keys)
        if k not in seen:
            seen.add(k)
            out.append(x)
    return sorted(out, key=lambda e: e["t"])


def _mix(silent: Path, out: Path, dur: float, tracks, cues, sounds_dir):
    """Voix (gain), musique (gain, atténuée sous les voix), bruitages (aux instants émis par la scène)."""
    inputs, parts, voices, music, fx = [], [], [], [], []
    for k, (aid, d, path, spec) in enumerate(tracks):
        inputs.append(str(path))
        lab = f"t{k}"
        parts.append(f"[{k + 1}:a]aresample=48000,aformat=channel_layouts=stereo,volume={spec.get('gain', 0)}dB,"
                     f"adelay={int(d * 1000)}:all=1[{lab}]")
        (music if spec.get("musique") else voices).append(lab)
    idx = {}
    if cues and sounds_dir:
        idx = json.loads((Path(sounds_dir) / "index.json").read_text(encoding="utf-8"))["sons"]
    for c in cues:
        if c["son"] not in idx:
            raise SystemExit(f"son inconnu : {c['son']} (bibliothèque : {sorted(idx)})")
        k = len(inputs)
        inputs.append(str(Path(sounds_dir) / idx[c["son"]]))
        lab = f"f{k}"
        parts.append(f"[{k + 1}:a]aresample=48000,aformat=channel_layouts=stereo,volume={c.get('gain', 0) - 6}dB,"
                     f"adelay={int(c['t'] * 1000)}:all=1[{lab}]")
        fx.append(lab)
    if not inputs:
        silent.replace(out)
        return
    chain = []
    if voices:
        chain.append("".join(f"[{v}]" for v in voices) + f"amix=inputs={len(voices)}:normalize=0[vx]")
    if music and voices:
        chain.append("[vx]asplit=2[vx1][vxsc]")
        chain.append("".join(f"[{m}]" for m in music) + f"amix=inputs={len(music)}:normalize=0[mu]")
        chain.append("[mu][vxsc]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=450:makeup=1[mud]")
        bus = ["[vx1]", "[mud]"]
    elif music:
        chain.append("".join(f"[{m}]" for m in music) + f"amix=inputs={len(music)}:normalize=0[mud]")
        bus = ["[mud]"]
    else:
        bus = ["[vx]"]
    bus += [f"[{f}]" for f in fx]
    # apad borné (whole_dur) : un apad infini suivi d'atrim bloquait ffmpeg 9 par intermittence (fin non propagée)
    chain.append("".join(bus) + f"amix=inputs={len(bus)}:normalize=0,apad=whole_dur={dur},atrim=0:{dur}[mix]")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(silent)]
    for x in inputs:
        cmd += ["-i", x]
    cmd += ["-filter_complex", ";".join(parts + chain), "-map", "0:v", "-map", "[mix]", "-c:v", "copy", "-c:a", "aac",
            "-b:a", "192k", "-ac", "2", "-t", f"{dur}", str(out)]
    try:
        rc = subprocess.run(cmd, stdin=subprocess.DEVNULL, timeout=max(120.0, 6 * dur)).returncode
    except subprocess.TimeoutExpired:
        raise SystemExit("ffmpeg (mixage) bloqué : délai dépassé (rien n'est écrit en silence)")
    if rc != 0:
        raise SystemExit("ffmpeg (mixage) a échoué")
    silent.unlink()


async def cmd_video(a):
    from playwright.async_api import async_playwright
    scene_js, out = Path(a.scene).resolve(), Path(a.sortie).resolve()
    t0 = time.monotonic()
    out.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser, page, info, _ = await open_scene(p, scene_js, a.module)
        await browser.close()
        fps, dur = int(info["fps"]), float(info["duration"])
        n = int(round(dur * fps))
        workers = max(1, min(int(a.workers), n))
        silent = out.with_suffix(".video.mp4")
        slots, ready = {}, asyncio.Event()
        jobs = [_worker(p, scene_js, a.module, range(k, n, workers), fps, a.image, a.qualite, slots, ready)
                for k in range(workers)]
        tasks = [asyncio.ensure_future(_writer(n, fps, a.image, silent, slots, ready))] + \
            [asyncio.ensure_future(j) for j in jobs]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        failed = [t for t in done if t.exception() is not None]
        if failed:                    # échec d'un navigateur ou de l'encodeur : tout arrêter, dire pourquoi
            for t in pending:
                t.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            raise SystemExit(f"rendu interrompu : {failed[0].exception()}")
        hashes, *res = [t.result() for t in tasks]
    t_frames = time.monotonic() - t0
    events = _dedupe([e for ev, _ in res for e in ev], ("t", "type", "label"))
    cues = _dedupe([c for _, cu in res for c in cu], ("t", "son"))
    tracks = _audio_paths(scene_js, info)
    _mix(silent, out, dur, tracks, cues, a.sons)
    prov = {"schema": "video-kit-scene-rendu/1", "fichier": str(out), "duree_s": dur, "fps": fps, "images": n,
            "rendu": "image par image (déterministe, sans capture temps réel)",
            "parallelisme": workers, "transfert_images": a.image,
            "scene": {"fichier": scene_js.name, "sha256": sha(scene_js)},
            "runtime_sha256": sha(RUNTIME),
            "modules": [{"fichier": Path(m).name, "sha256": sha(Path(m))} for m in a.module],
            "pistes": [{"id": i, "debut_s": d, "fichier": pth.name, "sha256": sha(pth),
                        "role": "musique" if sp.get("musique") else "voix", "gain_db": sp.get("gain", 0)}
                       for i, d, pth, sp in tracks],
            "sons": ({"dossier": str(Path(a.sons).resolve()),
                      "index_sha256": sha(Path(a.sons) / "index.json")} if a.sons and cues else None),
            "evenements": events, "indices_sonores": cues,
            "empreintes_images_1_par_seconde": hashes,
            "temps_rendu_s": round(time.monotonic() - t0, 2), "temps_images_s": round(t_frames, 2),
            "sortie_sha256": sha(out)}
    Path(str(out) + ".provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
    print(f"RENDU {out} ({n} images, {workers} processus, {prov['temps_rendu_s']} s)")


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


def _spatial_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("vk_spatial", Path(__file__).with_name("spatial.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def cmd_spatial(a):
    from playwright.async_api import async_playwright
    SP = _spatial_module()
    scene_js = Path(a.scene).resolve()
    async with async_playwright() as p:
        browser, page, info, _ = await open_scene(p, scene_js, a.module)
        await inject_audio(page, scene_js, info)
        dur = float(info["duration"])
        if a.instants:
            inst = [float(x) for x in a.instants.split(",") if x.strip()]
        else:
            n = int(dur / a.pas)
            inst = [round(k * a.pas, 4) for k in range(n + 1) if k * a.pas <= dur - 1e-6]
        samples = []
        for t in inst:
            els = await page.evaluate("(t) => VK.spatial(t)", t)
            samples.append({"t": t, "elements": els})
        await browser.close()
    rep = SP.analyze(samples)
    rep["scene"] = scene_js.name
    if a.releves:
        rep["releves"] = samples
    if a.sortie:
        Path(a.sortie).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1) if a.json else SP.to_text(rep))
    if rep.get("critiques"):
        raise SystemExit(1)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name in ("video", "images", "check", "spatial"):
        x = sp.add_parser(name)
        x.add_argument("scene")
        if name == "video":
            x.add_argument("sortie")
            x.add_argument("--workers", type=int, default=1, help="navigateurs en parallèle (images identiques)")
            x.add_argument("--image", choices=("png", "jpeg"), default="png", help="transfert des images depuis Chrome")
            x.add_argument("--qualite", type=float, default=0.95, help="qualité JPEG (0–1)")
            x.add_argument("--sons", help="bibliothèque de sons (index.json) pour les indices sonores de la scène")
        if name == "images":
            x.add_argument("dossier")
        if name == "spatial":
            x.add_argument("--instants", help="instants précis (sinon tous les --pas secondes)")
            x.add_argument("--pas", type=float, default=0.25)
            x.add_argument("--json", action="store_true")
            x.add_argument("--sortie")
            x.add_argument("--releves", action="store_true", help="joint les relevés bruts (éléments par instant)")
        elif name != "video":
            x.add_argument("--instants", required=True)
        x.add_argument("--module", action="append", default=[])
    a = ap.parse_args()
    if a.cmd == "video":
        asyncio.run(cmd_video(a))
    elif a.cmd == "spatial":
        asyncio.run(cmd_spatial(a))
    else:
        asyncio.run(cmd_images(a, check=a.cmd == "check"))


if __name__ == "__main__":
    main()
