"""Chemins, plateforme, manifestes, état persistant et exécution de commandes."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


def _find_kit_root() -> Path:
    """Résout la racine du kit : variable VIDEO_KIT_ROOT, dépôt git, données embarquées dans le paquet
    (pip/pipx) ou dossier partagé du préfixe Python (Homebrew / wheel data)."""
    env_root = os.environ.get("VIDEO_KIT_ROOT")
    if env_root:
        p = Path(env_root).expanduser().resolve()
        if (p / "manifests" / "components.json").is_file():
            return p
    here = Path(__file__).resolve()
    candidates = [
        here.parents[2],
        here.parent / "_kit_data",
        Path(sys.prefix) / "share" / "kit-montage-video",
    ]
    for cand in candidates:
        if (cand / "manifests" / "components.json").is_file():
            return cand
    return here.parents[2]


KIT_ROOT = _find_kit_root()
MANIFEST_DIR = KIT_ROOT / "manifests"
SKILLS_SRC = KIT_ROOT / "skills"

# Fichiers parasites à ignorer partout (caches Python, métadonnées macOS/exFAT).
IGNORED_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db"}


def _ignored(name: str) -> bool:
    return name in IGNORED_NAMES or name.startswith("._") or name.endswith(".pyc")


# --------------------------------------------------------------------- sortie
def _supports_utf8() -> bool:
    enc = (getattr(sys.stdout, "encoding", "") or "").lower()
    return "utf" in enc


for _flux in (sys.stdout, sys.stderr):
    try:
        _flux.reconfigure(encoding="utf-8")  # console Windows
    except Exception:
        pass

SYMBOLS = {"ok": "✓", "warn": "⚠", "fail": "✗", "skip": "·", "info": "→"}


def say(kind: str, text: str) -> None:
    print(f"    {SYMBOLS.get(kind, '-')} {text}", flush=True)


def step(text: str) -> None:
    print(f"\n==> {text}", flush=True)


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


# --------------------------------------------------------------------- chemins
class Paths:
    """Tous les emplacements utilisés par le kit, dérivés d'un HOME surchargeable (tests)."""

    def __init__(self, home: Optional[Path] = None):
        env_home = os.environ.get("VIDEO_KIT_HOME")
        self.home = Path(home or env_home or Path.home()).expanduser()
        self.claude = self.home / ".claude"
        self.skills = self.claude / "skills"
        self.models = self.claude / "models"
        self.venv = self.claude / "video-venv"
        self.state_dir = self.claude / "video-kit"
        self.state_file = self.state_dir / "state.json"
        self.backups = self.state_dir / "backups"
        self.tmp = self.state_dir / "tmp"
        self.logs = self.state_dir / "logs"
        self.bench = self.state_dir / "benchmarks"

    def expand(self, template: str, plat: "Platform") -> str:
        return (template.replace("{models}", str(self.models))
                .replace("{claude}", str(self.claude))
                .replace("{home}", str(self.home))
                .replace("{brew_prefix}", plat.brew_prefix or "/opt/homebrew"))

    def new_tmpdir(self, prefix: str) -> Path:
        """Dossier temporaire unique (jamais un chemin fixe partagé)."""
        self.tmp.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=prefix, dir=self.tmp))


# --------------------------------------------------------------------- plateforme
class Platform:
    def __init__(self) -> None:
        self.os = sys.platform  # darwin | linux | win32
        self.arch = platform.machine().lower()
        self.brew = self._find_brew()
        self.brew_prefix = self._brew_prefix()
        override = os.environ.get("VIDEO_KIT_PM")
        self.pm = override if override else self._package_manager()

    @property
    def is_apple_silicon(self) -> bool:
        return self.os == "darwin" and self.arch in ("arm64", "aarch64")

    @property
    def is_intel_mac(self) -> bool:
        return self.os == "darwin" and self.arch in ("x86_64", "i386")

    def _find_brew(self) -> Optional[str]:
        found = trusted_which("brew")
        if found:
            return found
        # Apple Silicon, Mac Intel, Linuxbrew : brew peut être installé sans être dans le PATH.
        for cand in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew", "/home/linuxbrew/.linuxbrew/bin/brew"):
            if os.access(cand, os.X_OK):
                return cand
        return None

    def _brew_prefix(self) -> Optional[str]:
        if not self.brew:
            return None
        # `brew --prefix` est la référence (/opt/homebrew sur Apple Silicon, /usr/local sur Intel).
        # Ne pas résoudre le lien : sur Intel /usr/local/bin/brew pointe vers /usr/local/Homebrew/bin/brew.
        rc, out = run([self.brew, "--prefix"], timeout=30)
        if rc == 0 and out.strip():
            return out.strip().splitlines()[-1]
        return str(Path(self.brew).parent.parent)

    def _package_manager(self) -> str:
        if self.os == "darwin":
            return "brew" if self.brew else "none"
        if self.os == "win32":
            return "winget" if trusted_which("winget") else "none"
        if self.brew:
            return "brew"
        for pm in ("apt", "dnf"):
            if trusted_which(pm if pm != "apt" else "apt-get"):
                return pm
        return "none"

    def describe(self) -> Dict[str, Any]:
        return {"os": self.os, "arch": self.arch, "package_manager": self.pm,
                "brew": self.brew, "brew_prefix": self.brew_prefix,
                "ram_gb": ram_gb(), "gpu": gpu_summary(self)}


def ram_gb() -> Optional[float]:
    try:
        if sys.platform == "darwin":
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=5)
            return round(int(out.strip()) / 1024 ** 3, 1)
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo") as fh:
                for line in fh:
                    if line.startswith("MemTotal"):
                        return round(int(line.split()[1]) / 1024 ** 2, 1)
        if sys.platform == "win32":
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return round(int(stat.ullTotalPhys) / 1024 ** 3, 1)
    except Exception:
        return None
    return None


def gpu_summary(plat: Platform) -> str:
    if plat.is_apple_silicon:
        return "Apple Silicon (Metal)"
    if trusted_which("nvidia-smi"):
        rc, out = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], timeout=10)
        if rc == 0 and out.strip():
            return "NVIDIA " + out.strip().splitlines()[0]
    return "aucun GPU accéléré détecté"


# --------------------------------------------------------------------- commandes
def _inside(parent: str, child: str) -> bool:
    try:
        rel = os.path.relpath(child, parent)
    except ValueError:  # lecteurs Windows différents
        return False
    return rel == os.curdir or not (rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel))


def trusted_which(name: str, path_value: Optional[str] = None) -> Optional[str]:
    """Comme shutil.which, mais jamais depuis le dossier courant : Windows y cherche un programme avant le PATH,
    et une entrée vide ou relative du PATH y renvoie partout. Même règle que trusted_program.py de HyperFrames."""
    norm = lambda p: os.path.normcase(os.path.realpath(os.path.abspath(p)))  # noqa: E731
    cwd = norm(os.getcwd())
    from_home_or_above = _inside(cwd, norm(os.path.expanduser("~")))
    exts = [""]
    if sys.platform == "win32":
        listed = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";")
        exts = list(dict.fromkeys([".exe"] + [e.strip().lower() for e in listed if e.strip()]))
    for raw in (os.environ.get("PATH", "") if path_value is None else path_value).split(os.pathsep):
        entry = raw.strip('"') if sys.platform == "win32" else raw
        if not entry or not os.path.isabs(entry):
            continue
        target = norm(entry)
        if target == cwd or (not from_home_or_above and _inside(cwd, target)):
            continue
        for ext in exts:
            cand = os.path.join(entry, name + ext)
            if os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
    return None


def _make_preexec(max_cpu_s: Optional[int], nice: Optional[int]) -> Optional[Callable[[], None]]:
    if os.name != "posix" or (max_cpu_s is None and nice is None):
        return None

    def _apply() -> None:
        if max_cpu_s is not None:
            import resource
            lim = max(1, int(max_cpu_s))
            resource.setrlimit(resource.RLIMIT_CPU, (lim, lim))
        if nice is not None:
            try:
                os.nice(int(nice))
            except OSError:
                pass
    return _apply


def _kill_process_tree(proc: subprocess.Popen) -> None:
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=2)
        except (ProcessLookupError, PermissionError, OSError):
            pass
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
    elif os.name == "nt":
        taskkill = trusted_which("taskkill")
        if taskkill:
            try:
                subprocess.run([taskkill, "/F", "/T", "/PID", str(proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
            except OSError:
                pass
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass
    try:
        proc.communicate(timeout=2)
    except Exception:
        pass
    if proc.stdout is not None:
        try:
            proc.stdout.close()
        except OSError:
            pass


def run(cmd: Sequence[str], timeout: int = 600, env: Optional[Dict[str, str]] = None,
        cwd: Optional[Path] = None, max_cpu_s: Optional[int] = None,
        nice: Optional[int] = None) -> Tuple[int, str]:
    """Exécute une commande sans shell, dans son propre groupe de processus (POSIX/Windows).
    En cas de dépassement de délai ou d'interruption, tout le groupe de processus (enfants inclus) est arrêté.
    Un programme donné par son nom est cherché dans le PATH seulement (jamais dans le dossier courant)."""
    cmd = list(cmd)
    if cmd and not os.path.isabs(cmd[0]) and os.sep not in cmd[0] and "/" not in cmd[0]:
        exe = trusted_which(cmd[0])
        if not exe:
            return 127, f"commande introuvable : {cmd[0]}"
        cmd[0] = exe
    preexec = _make_preexec(max_cpu_s, nice)
    kw: Dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
                          "text": True, "encoding": "utf-8", "errors": "replace",
                          "env": {**os.environ, **(env or {})}, "cwd": cwd}
    if os.name == "posix":
        kw["start_new_session"] = True
        if preexec is not None:
            kw["preexec_fn"] = preexec
    elif os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        proc = subprocess.Popen(cmd, **kw)
    except FileNotFoundError:
        return 127, f"commande introuvable : {cmd[0]}"
    except OSError as exc:
        return 126, f"{cmd[0]} : {exc}"
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, out or ""
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        return 124, f"délai dépassé ({timeout} s) : {' '.join(cmd)}"
    except KeyboardInterrupt:
        _kill_process_tree(proc)
        raise


# --------------------------------------------------------------------- manifestes
def load_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_components(path: Optional[Path] = None) -> Dict[str, Any]:
    return load_json(path or MANIFEST_DIR / "components.json")


def load_skills_registry(path: Optional[Path] = None) -> Dict[str, Any]:
    return load_json(path or MANIFEST_DIR / "skills.json")


def resolve_profile(manifest: Dict[str, Any], profile: str, _stack: Tuple[str, ...] = ()) -> List[str]:
    """Liste ordonnée et sans doublon des composants d'un profil (avec ses inclusions).
    Les inclusions en losange sont permises ; seul un vrai cycle (profil inclus par lui-même) est refusé."""
    profiles = manifest["profiles"]
    if profile not in profiles:
        raise KeyError(f"profil inconnu : {profile} (disponibles : {', '.join(profiles)})")
    if profile in _stack:
        raise ValueError(f"inclusion circulaire de profils : {' → '.join(_stack + (profile,))}")
    out: List[str] = []
    for inc in profiles[profile].get("includes", []):
        for comp in resolve_profile(manifest, inc, _stack + (profile,)):
            if comp not in out:
                out.append(comp)
    for comp in profiles[profile].get("components", []):
        if comp not in manifest["components"]:
            raise KeyError(f"profil {profile} : composant inconnu {comp}")
        if comp not in out:
            out.append(comp)
    return out


def is_required(component: Dict[str, Any], plat: Platform) -> bool:
    """Obligatoire, éventuellement seulement sur certaines plateformes (ex. whisper-cpp n'a pas de paquet winget)."""
    if not component.get("required"):
        return False
    only = component.get("required_platforms")
    return not only or plat.os in only


def applies_to(component: Dict[str, Any], plat: Platform) -> bool:
    plats = component.get("platforms")
    return not plats or plat.os in plats


# --------------------------------------------------------------------- empreintes
def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def tree_hash(root: Path) -> Optional[str]:
    """Empreinte stable d'un dossier (chemins relatifs + contenus), parasites ignorés."""
    if not root.is_dir():
        return None
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _ignored(d))
        for name in sorted(f for f in filenames if not _ignored(f)):
            full = Path(dirpath) / name
            rel = full.relative_to(root).as_posix()
            h.update(rel.encode() + b"\0")
            h.update(sha256_file(full).encode() + b"\n")
    return h.hexdigest()


def copytree_clean(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, ignore=lambda _d, names: [n for n in names if _ignored(n)])


def atomic_write(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Écriture atomique via fichier temporaire puis os.replace."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(content, encoding=encoding)
    os.replace(tmp, p)


# --------------------------------------------------------------------- état
class State:
    """État persistant (~/.claude/video-kit/state.json) avec journal de transactions."""

    def __init__(self, paths: Paths):
        self.paths = paths
        self.data: Dict[str, Any] = {"schema": 1, "profile": None, "components": {},
                                     "skills": {}, "transactions": []}
        if paths.state_file.exists():
            try:
                self.data.update(load_json(paths.state_file))
            except (json.JSONDecodeError, OSError) as exc:
                broken = paths.state_file.with_suffix(f".corrompu-{uuid.uuid4().hex[:6]}.json")
                shutil.move(str(paths.state_file), str(broken))
                say("warn", f"état illisible ({exc}) : mis de côté dans {broken}")

    def save(self) -> None:
        self.paths.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.paths.state_file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, self.paths.state_file)

    # -- transactions
    def begin(self, kind: str, **meta: Any) -> Dict[str, Any]:
        tx = {"id": _dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4],
              "kind": kind, "started": now_iso(), "finished": None, "result": None,
              "actions": [], "reverted": False, **meta}
        self.data["transactions"].append(tx)
        self.save()
        return tx

    def record(self, tx: Dict[str, Any], **action: Any) -> None:
        action["at"] = now_iso()
        tx["actions"].append(action)
        self.save()  # écrit à chaque action : un arrêt brutal reste réversible

    def finish(self, tx: Dict[str, Any], result: str) -> None:
        tx["finished"] = now_iso()
        tx["result"] = result
        self.save()

    def backup_dir(self, tx: Dict[str, Any]) -> Path:
        d = self.paths.backups / tx["id"]
        d.mkdir(parents=True, exist_ok=True)
        return d
