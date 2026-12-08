"""Outils communs aux tests : HOME isolé, médias synthétiques, serveur HTTP local."""
import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT / "tools"))

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
needs_ffmpeg = unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe absents")


class SandboxCase(unittest.TestCase):
    """Chaque test a son propre HOME : le vrai ~/.claude et ~/Downloads ne sont jamais touchés."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vk-test-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self._env = {k: os.environ.get(k) for k in ("VIDEO_KIT_HOME", "SHELL", "A_PUBLIER_DIR", "VIDEO_KIT_PM")}
        os.environ["VIDEO_KIT_HOME"] = str(self.home)
        os.environ["SHELL"] = "/bin/zsh"
        os.environ["A_PUBLIER_DIR"] = str(self.home / "Downloads" / "A-PUBLIER")
        os.environ["VIDEO_KIT_PM"] = "none"  # aucun appel à brew/apt/winget pendant les tests

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@functools.lru_cache(maxsize=None)
def media_dir() -> Path:
    """Médias synthétiques générés une fois par session de tests."""
    d = Path(tempfile.mkdtemp(prefix="vk-media-"))
    v916 = ["-f", "lavfi", "-i", "testsrc2=s=540x960:r=30:d=6"]
    sine = ["-f", "lavfi", "-i", "sine=f=440:r=48000:d=6"]
    enc = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    ffmpeg(*v916, *sine, *enc, str(d / "raw.mp4"))
    ffmpeg("-i", str(d / "raw.mp4"), "-af", "loudnorm=I=-14:TP=-1.5:LRA=7", "-ar", "48000", "-c:v", "copy",
           "-c:a", "aac", str(d / "good.mp4"))
    ffmpeg("-f", "lavfi", "-i", "color=black:s=540x960:r=30:d=6", *sine, *enc, str(d / "black.mp4"))
    ffmpeg(*v916, *sine, "-af", "volume=30dB", *enc, str(d / "clipped.mp4"))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=6", "-c:v", "libx264", "-preset", "ultrafast",
           "-pix_fmt", "yuv420p", str(d / "noaudio.mp4"))
    ffmpeg(*v916, "-f", "lavfi", "-i", "sine=f=440:r=48000:d=3", "-c:v", "libx264", "-preset", "ultrafast",
           "-pix_fmt", "yuv420p", "-c:a", "aac", str(d / "short_audio.mp4"))
    # Titre minimaliste : petit élément clair (~0,5 % des pixels) sur fond noir — ne doit pas être « noir »
    ffmpeg("-f", "lavfi", "-i", "color=black:s=540x960:r=30:d=6", *sine,
           "-vf", "drawbox=x=210:y=470:w=120:h=20:color=white:t=fill", *enc, str(d / "dark_title.mp4"))
    (d / "truncated.mp4").write_bytes((d / "good.mp4").read_bytes()[:20000])
    # Plans connus : coupes à 2 s et 5 s
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-f", "lavfi", "-i", "smptebars=s=640x360:r=30:d=3",
           "-f", "lavfi", "-i", "color=c=red:s=640x360:r=30:d=2",
           "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-c:v", "libx264",
           "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(d / "cuts.mp4"))
    return d


class LocalServer:
    """Serveur HTTP local (127.0.0.1) servant un dossier, pour tester les téléchargements sans réseau."""

    def __init__(self, root: Path):
        handler = functools.partial(_QuietHandler, directory=str(root))
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass
