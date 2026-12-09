"""Calcule l'empreinte (tree_hash) de chaque skill à chaque version publiée du kit.

Sert à reconnaître une skill installée par une ancienne version du kit (même sans state.json, cas de
l'ancien install.sh) : elle peut alors être mise à jour ou retirée sans risque de perdre une modification
de l'utilisateur. Usage : python3 tools/dev/skills_history.py  (réécrit manifests/skills-history.json)
"""
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT / "tools"))
from video_kit.core import tree_hash  # noqa: E402


def commits():
    out = subprocess.check_output(["git", "-C", str(KIT), "rev-list", "--reverse", "HEAD", "--", "skills"], text=True, encoding="utf-8")
    return out.split()


def main():
    hist = {}
    for c in commits():
        with tempfile.TemporaryDirectory(prefix="vk-hist-") as tmp:
            arch = Path(tmp) / "s.tar"
            subprocess.run(["git", "-C", str(KIT), "archive", "--format=tar", "-o", str(arch), c, "skills"], check=True)
            with tarfile.open(arch) as t:
                kw = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
                t.extractall(tmp, **kw)  # archive produite localement par git à partir du dépôt
            root = Path(tmp) / "skills"
            for d in sorted(p for p in root.iterdir() if p.is_dir()):
                h = tree_hash(d)
                lst = hist.setdefault(d.name, [])
                if h not in [e["hash"] for e in lst]:
                    lst.append({"hash": h, "commit": c[:7]})
    out = {"schema": 1, "notes": "Empreintes des skills publiées par les versions successives du kit (git). "
                                 "Générées par tools/dev/skills_history.py.", "skills": hist}
    (KIT / "manifests" / "skills-history.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n",
                                                           encoding="utf-8")
    print(f"{len(hist)} skills, {sum(len(v) for v in hist.values())} empreintes")


if __name__ == "__main__":
    main()
