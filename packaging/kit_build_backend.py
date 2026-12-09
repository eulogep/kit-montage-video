"""Backend PEP 517 minimal en Python standard uniquement (aucune dépendance de build : fonctionne hors ligne
avec `pip install --no-build-isolation .`, `pipx install .`, `pip wheel --no-build-isolation .`).

Embarque `tools/video_kit/` ainsi que les données du kit (`manifests/`, `skills/`, `third_party/`) dans
`video_kit/_kit_data/` afin que `video-kit` fonctionne depuis n'importe quel dossier après installation.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import tarfile
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

DIST_NAME = "kit_montage_video"
PKG_NAME = "kit-montage-video"
ROOT = Path(__file__).resolve().parents[1]
IGNORED = {"__pycache__", ".DS_Store", "Thumbs.db", ".git"}


def _ignored(name: str) -> bool:
    return name in IGNORED or name.startswith("._") or name.endswith(".pyc")


def _version() -> str:
    txt = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', txt)
    if not m:
        raise RuntimeError("version introuvable dans pyproject.toml")
    return m.group(1)


def _metadata_text(ver: str) -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8") if (ROOT / "README.md").is_file() else ""
    headers = [
        "Metadata-Version: 2.1",
        f"Name: {PKG_NAME}",
        f"Version: {ver}",
        "Summary: Outillage local, déterministe et réversible pour le montage vidéo avec Claude Code.",
        "License: MIT",
        "Requires-Python: >=3.9",
        "Description-Content-Type: text/markdown",
        "",
        readme,
    ]
    return "\n".join(headers)


def _wheel_text() -> str:
    return "\n".join([
        "Wheel-Version: 1.0",
        "Generator: kit-montage-video-backend",
        "Root-Is-Purelib: true",
        "Tag: py3-none-any",
        "",
    ])


def _entry_points_text() -> str:
    return "[console_scripts]\nvideo-kit = video_kit.cli:main\n"


def _iter_tree(src_root: Path, arc_prefix: str) -> Iterable[Tuple[Path, str]]:
    if not src_root.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = sorted(d for d in dirnames if not _ignored(d))
        for fn in sorted(f for f in filenames if not _ignored(f)):
            full = Path(dirpath) / fn
            rel = full.relative_to(src_root).as_posix()
            yield full, f"{arc_prefix}/{rel}"


def _record_line(arcname: str, data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
    return f"{arcname},sha256={digest},{len(data)}"


def get_requires_for_build_wheel(config_settings: Optional[Dict[str, str]] = None) -> List[str]:
    return []


def get_requires_for_build_sdist(config_settings: Optional[Dict[str, str]] = None) -> List[str]:
    return []


def prepare_metadata_for_build_wheel(metadata_directory: str,
                                     config_settings: Optional[Dict[str, str]] = None) -> str:
    ver = _version()
    dist_info = f"{DIST_NAME}-{ver}.dist-info"
    dest = Path(metadata_directory) / dist_info
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "METADATA").write_text(_metadata_text(ver), encoding="utf-8")
    (dest / "WHEEL").write_text(_wheel_text(), encoding="utf-8")
    (dest / "entry_points.txt").write_text(_entry_points_text(), encoding="utf-8")
    return dist_info


def build_wheel(wheel_directory: str, config_settings: Optional[Dict[str, str]] = None,
                metadata_directory: Optional[str] = None) -> str:
    if (ROOT / "skills" / "remotion-best-practices" / "rules").exists():
        raise RuntimeError("refus d'empaquetage : skills/remotion-best-practices/rules (sans licence amont) encore présent")
    ver = _version()
    whl_name = f"{DIST_NAME}-{ver}-py3-none-any.whl"
    whl_path = Path(wheel_directory) / whl_name
    dist_info = f"{DIST_NAME}-{ver}.dist-info"
    records: List[str] = []

    with zipfile.ZipFile(whl_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        def add_bytes(arcname: str, data: bytes) -> None:
            zi = zipfile.ZipInfo(arcname, date_time=(2026, 12, 9, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)
            records.append(_record_line(arcname, data))

        for src, arc in _iter_tree(ROOT / "tools" / "video_kit", "video_kit"):
            add_bytes(arc, src.read_bytes())
        for folder in ("manifests", "skills", "third_party"):
            for src, arc in _iter_tree(ROOT / folder, f"video_kit/_kit_data/{folder}"):
                add_bytes(arc, src.read_bytes())

        add_bytes(f"{dist_info}/METADATA", _metadata_text(ver).encode("utf-8"))
        add_bytes(f"{dist_info}/WHEEL", _wheel_text().encode("utf-8"))
        add_bytes(f"{dist_info}/entry_points.txt", _entry_points_text().encode("utf-8"))
        records.append(f"{dist_info}/RECORD,,")
        zf.writestr(f"{dist_info}/RECORD", ("\n".join(records) + "\n").encode("utf-8"))
    return whl_name


def build_sdist(sdist_directory: str, config_settings: Optional[Dict[str, str]] = None) -> str:
    ver = _version()
    tar_name = f"{DIST_NAME}-{ver}.tar.gz"
    tar_path = Path(sdist_directory) / tar_name
    prefix = f"{DIST_NAME}-{ver}"
    include_files = ("LICENSE", "pyproject.toml", "README.md", "CHANGELOG.md", "CLAUDE.md", "THIRD_PARTY_NOTICES.md",
                     "install.sh", "install.ps1")
    include_dirs = ("bin", "tools", "manifests", "skills", "third_party", "packaging", "docs")

    with tarfile.open(tar_path, "w:gz") as tf:
        for fn in include_files:
            p = ROOT / fn
            if p.is_file():
                tf.add(p, arcname=f"{prefix}/{fn}")
        for d in include_dirs:
            for src, arc in _iter_tree(ROOT / d, f"{prefix}/{d}"):
                tf.add(src, arcname=arc)
    return tar_name
