"""Aides d'empaquetage : construction d'un wheel PEP 517 (pour pip / pipx) et génération de formule Homebrew."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Dict

from . import __version__
from .core import KIT_ROOT


def pep440_version(version: str = __version__) -> str:
    return re.sub(r"-p\d+$", "", version)


def render_homebrew_formula(url: str, sha256: str, version: str = __version__) -> str:
    """Génère une formule Homebrew (tap) pour installer `video-kit` avec ses manifestes et skills."""
    if not url.startswith("https://"):
        raise ValueError(f"URL HTTPS attendue pour la formule Homebrew : {url}")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
        raise ValueError("empreinte SHA-256 (64 caractères hexadécimaux) attendue")
    ver = pep440_version(version)
    return f'''class VideoKit < Formula
  desc "Outillage local et réversible pour le montage vidéo avec Claude Code"
  homepage "https://github.com/eulogep/kit-montage-video"
  url "{url}"
  sha256 "{sha256.lower()}"
  version "{ver}"
  license "MIT"

  depends_on "ffmpeg"
  depends_on "python@3.13"

  def install
    libexec.install "bin", "tools", "manifests", "skills", "third_party"
    (bin/"video-kit").write_env_script(
      libexec/"bin/video-kit",
      VIDEO_KIT_ROOT:   libexec,
      VIDEO_KIT_PYTHON: Formula["python@3.13"].opt_bin/"python3.13",
    )
  end

  test do
    assert_match "video-kit", shell_output("#{{bin}}/video-kit --version")
    assert_match "minimal", shell_output("#{{bin}}/video-kit profiles")
    system bin/"video-kit", "registry"
  end
end
'''


def build_local_wheel(out_dir: Path) -> Dict[str, Any]:
    """Construit le wheel `.whl` dans `out_dir` via le backend PEP 517 embarqué (aucune dépendance)."""
    import importlib.util
    backend_file = KIT_ROOT / "packaging" / "kit_build_backend.py"
    if not backend_file.is_file():
        raise FileNotFoundError(f"backend d'empaquetage introuvable : {backend_file} (lancer depuis le dépôt du kit)")
    spec = importlib.util.spec_from_file_location("kit_build_backend", backend_file)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out_dir = Path(out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = mod.build_wheel(str(out_dir))
    whl = out_dir / name
    sha = hashlib.sha256(whl.read_bytes()).hexdigest()
    return {"wheel": str(whl), "taille_octets": whl.stat().st_size, "sha256": sha}
