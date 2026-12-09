#!/usr/bin/env python3
"""Pilote un Studio d'animation web local avec Chrome sans interface (playwright). Autonome : n'importe rien du kit,
pour tourner avec le Python qui a playwright (voir animation.render_python).

  animation_render.py preview <index.html> <projet.json> <dossier> [--cle K] [scènes…]
      -> une PNG par scène + contact.png
  animation_render.py video <index.html> <projet.json> <sortie-sans-ext> [--cle K] [--audio voix.wav]
      -> export du Studio (WebM/MP4, temps réel). Avec --audio, la voix off est chargée dans le Studio avant
         l'export : la piste son est enregistrée et les bouches des personnages qui parlent suivent la voix.
         Dernière ligne imprimée : « EXPORT <chemin> ».
"""
import argparse
import asyncio
import json
import os
from pathlib import Path


def find_chrome():
    for c in (os.environ.get("CHROME_PATH"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        # chemins fixes ou CHROME_PATH explicite : pas de recherche dans le PATH (politique du kit)
        if c and Path(c).exists():
            return c
    return None


async def open_studio(p, index, project_text, key, downloads=False):
    args = ["--autoplay-policy=no-user-gesture-required", "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"]
    exe = find_chrome()
    browser = await (p.chromium.launch(executable_path=exe, args=args) if exe else p.chromium.launch(args=args))
    page = await browser.new_page(accept_downloads=downloads, viewport={"width": 1500, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.add_init_script(f"localStorage.setItem({json.dumps(key)}, {json.dumps(project_text)})")
    await page.goto(Path(index).resolve().as_uri())
    await page.wait_for_timeout(1000)
    return browser, page, errors


async def preview(index, project, out_dir, key, scenes):
    from playwright.async_api import async_playwright
    text = Path(project).read_text(encoding="utf-8")
    n = len(json.loads(text)["scenes"])
    scenes = scenes or sorted({1, 2, max(1, n // 4), max(1, n // 2), max(1, 3 * n // 4), n})
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    shots = []
    async with async_playwright() as p:
        browser, page, errors = await open_studio(p, index, text, key)
        for i in scenes:
            if not 1 <= i <= n:
                continue
            await page.click(f"#sceneList li:nth-child({i})")
            await page.wait_for_timeout(450)
            f = out / f"scene-{i:02d}.png"
            await page.locator("#canvas").screenshot(path=str(f))
            shots.append(f)
        await browser.close()
    try:
        from PIL import Image
        ims = [Image.open(f).convert("RGB").resize((640, 360)) for f in shots]
        rows = (len(ims) + 1) // 2
        sheet = Image.new("RGB", (1280, 360 * rows), "white")
        for k, im in enumerate(ims):
            sheet.paste(im, ((k % 2) * 640, (k // 2) * 360))
        sheet.save(out / "contact.png")
    except ImportError:
        print("Pillow absent : pas de planche contact.png")
    if errors:
        print("ERREURS PAGE :", errors)
    print("scènes :", ", ".join(map(str, scenes)))


async def video(index, project, out_base, key, audio):
    from playwright.async_api import async_playwright
    text = Path(project).read_text(encoding="utf-8")
    total = sum(s["duration"] for s in json.loads(text)["scenes"])
    async with async_playwright() as p:
        browser, page, errors = await open_studio(p, index, text, key, downloads=True)
        if audio:
            await page.set_input_files("#fileAudio", str(Path(audio).resolve()))
            await page.wait_for_function(
                "document.querySelector('#audioName') && document.querySelector('#audioName').textContent.includes('·')",
                timeout=30000)
        async with page.expect_download(timeout=int((total + 120) * 1000)) as d:
            await page.click("#btnExport")
        dl = await d.value
        ext = dl.suggested_filename.rsplit(".", 1)[-1] if "." in dl.suggested_filename else "webm"
        dst = Path(f"{out_base}.{ext}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        await dl.save_as(str(dst))
        await browser.close()
    if errors:
        print("ERREURS PAGE :", errors)
    print(f"EXPORT {dst}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("preview", "video"))
    ap.add_argument("index")
    ap.add_argument("project")
    ap.add_argument("out")
    ap.add_argument("scenes", nargs="*", type=int)
    ap.add_argument("--cle", default="wms-studio-project-v1")
    ap.add_argument("--audio")
    a = ap.parse_args()
    if a.mode == "preview":
        asyncio.run(preview(a.index, a.project, a.out, a.cle, a.scenes))
    else:
        asyncio.run(video(a.index, a.project, a.out, a.cle, a.audio))


if __name__ == "__main__":
    main()
