"""Génération IA par ComfyUI (local ou distant), sous contrôle du budget.

API utilisée (lue dans ComfyUI server.py, commit 58273d2 du 2026-12-08) : POST /prompt {"prompt", "client_id",
"prompt_id"} → {"prompt_id"} ; GET /history/{prompt_id} → {id: {"outputs": {nœud: {"images": [{"filename",
"subfolder", "type"}]}}, "status": {"status_str", "completed"}}} ; GET /view?filename&subfolder&type ;
GET /system_stats. Le kit n'a été testé que contre un serveur simulé qui reproduit ces routes : **aucun
ComfyUI réel n'a été testé**.

Règles :
- serveur local (127.0.0.1, localhost, ::1) : gratuit, aucune confirmation ;
- serveur distant : `confirmer=True` obligatoire (le texte du prompt part sur ce serveur), coût estimé déclaré ;
  un coût > 0 exige un budget mensuel suffisant (`video-kit budget`) et il est noté comme dépense estimée,
  même en cas d'échec après l'envoi (le service peut facturer) ;
- aucun média local n'est envoyé : le kit n'utilise pas /upload ; un workflow qui charge une image doit la
  trouver déjà sur le serveur ;
- chaque fichier produit a une fiche de provenance `<fichier>.provenance.json` (contenu généré par IA) ;
- rien n'est écrasé.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .core import now_iso

DEFAULT_SERVER = os.environ.get("VIDEO_KIT_COMFYUI", "http://127.0.0.1:8188")
PLACEHOLDER = re.compile(r"\{\{([a-z_][a-z0-9_]*)\}\}")
MAX_DOWNLOAD = 4 << 30  # 4 Gio par fichier


class GenerationRefused(RuntimeError):
    """Refus volontaire (politique de coût, confirmation, confidentialité) : rien n'a été envoyé."""


def is_local(server: str) -> bool:
    host = urllib.parse.urlsplit(server).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_server_url(server: str) -> str:
    u = urllib.parse.urlsplit(server)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(f"adresse de serveur invalide : {server!r} (http(s)://hôte:port attendu)")
    if u.username or u.password:
        raise ValueError("ne pas mettre d'identifiants dans l'adresse du serveur")
    if u.scheme == "http" and not is_local(server):
        raise GenerationRefused(f"{server} : serveur distant en http non chiffré ; utiliser https")
    return server.rstrip("/")


# ---------------------------------------------------------------------------- workflow
def load_workflow(path: Path) -> Dict[str, Any]:
    wf = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(wf, dict) and isinstance(wf.get("nodes"), list):
        raise ValueError("workflow au format de l'interface : l'exporter au format API (menu Workflow → Export (API))")
    if not isinstance(wf, dict) or not wf or not all(
            isinstance(n, dict) and isinstance(n.get("class_type"), str) and isinstance(n.get("inputs"), dict)
            for n in wf.values()):
        raise ValueError("workflow invalide : objet {id: {class_type, inputs}} attendu (format API de ComfyUI)")
    return wf


def placeholders(wf: Dict[str, Any]) -> List[str]:
    found = set()
    for node in wf.values():
        for v in node["inputs"].values():
            if isinstance(v, str):
                found.update(PLACEHOLDER.findall(v))
    return sorted(found)


def fill(wf: Dict[str, Any], values: Dict[str, Any]) -> Dict[str, Any]:
    """Remplace les `{{nom}}` des entrées texte. Une entrée qui n'est qu'un `{{nom}}` prend la valeur typée
    (nombre). Toute valeur manquante ou inutilisée est une erreur : pas de génération à moitié paramétrée."""
    need = placeholders(wf)
    missing = [k for k in need if k not in values]
    unused = [k for k in values if k not in need]
    if missing:
        raise ValueError("valeurs manquantes : " + ", ".join(missing))
    if unused:
        raise ValueError("valeurs sans emplacement {{…}} dans le workflow : " + ", ".join(unused))
    out = json.loads(json.dumps(wf))
    for node in out.values():
        for k, v in list(node["inputs"].items()):
            if not isinstance(v, str):
                continue
            whole = PLACEHOLDER.fullmatch(v)
            if whole:
                node["inputs"][k] = values[whole.group(1)]
            else:
                node["inputs"][k] = PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), v)
    return out


def parse_values(pairs: List[str]) -> Dict[str, Any]:
    vals: Dict[str, Any] = {}
    for p in pairs or []:
        if "=" not in p:
            raise ValueError(f"--valeur nom=valeur attendu : {p!r}")
        k, v = p.split("=", 1)
        k = k.strip()
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", k):
            raise ValueError(f"nom de valeur invalide : {k!r}")
        if re.fullmatch(r"-?\d+", v):
            vals[k] = int(v)
        elif re.fullmatch(r"-?\d+\.\d+", v):
            vals[k] = float(v)
        else:
            vals[k] = v
    return vals


# ---------------------------------------------------------------------------- client
class ComfyClient:
    def __init__(self, server: str, timeout: float = 30.0):
        self.server = check_server_url(server)
        self.timeout = timeout

    def _req(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.server + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            raise RuntimeError(f"ComfyUI {method} {path} : HTTP {e.code} {detail}") from None

    def system_stats(self) -> Dict[str, Any]:
        return self._req("GET", "/system_stats")

    def queue(self, wf: Dict[str, Any], client_id: str, prompt_id: str) -> str:
        res = self._req("POST", "/prompt", {"prompt": wf, "client_id": client_id, "prompt_id": prompt_id})
        if res.get("node_errors"):
            raise RuntimeError(f"ComfyUI refuse le workflow : {json.dumps(res['node_errors'])[:500]}")
        return res.get("prompt_id") or prompt_id

    def history(self, prompt_id: str) -> Optional[Dict[str, Any]]:
        res = self._req("GET", "/history/" + urllib.parse.quote(prompt_id))
        return res.get(prompt_id)

    def download(self, item: Dict[str, Any], dest: Path) -> int:
        q = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                                    "type": item.get("type", "output")})
        n = 0
        with urllib.request.urlopen(self.server + "/view?" + q, timeout=self.timeout) as r, open(dest, "xb") as fh:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                n += len(chunk)
                if n > MAX_DOWNLOAD:
                    raise RuntimeError("fichier produit trop gros")
                fh.write(chunk)
        return n


def _outputs(entry: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = []
    for node_id, out in (entry.get("outputs") or {}).items():
        for key, lst in out.items():
            if isinstance(lst, list):
                for it in lst:
                    if isinstance(it, dict) and isinstance(it.get("filename"), str):
                        items.append({**it, "_node": node_id, "_kind": key})
    return items


def _free_name(folder: Path, name: str) -> Path:
    base = Path(name).name  # aucun chemin venant du serveur
    if not base or base.startswith(".") or base in ("..",):
        raise RuntimeError(f"nom de fichier refusé : {name!r}")
    p = folder / base
    i = 1
    while p.exists() or Path(str(p) + ".provenance.json").exists():
        p = folder / f"{Path(base).stem}-{i}{Path(base).suffix}"
        i += 1
    return p


# ---------------------------------------------------------------------------- politique + exécution
def authorise(server: str, estimated_cost: Optional[float], confirm: bool,
              budget: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Décide si l'appel est permis ; lève GenerationRefused sinon. Retourne la décision (pour la provenance)."""
    local = is_local(server)
    if local:
        return {"serveur_local": True, "cout_estime": 0.0, "confirmation": confirm}
    if not confirm:
        raise GenerationRefused(f"serveur distant {server} : le prompt y serait envoyé ; relancer avec --confirmer "
                                "après accord explicite de l'utilisateur")
    if estimated_cost is None:
        raise GenerationRefused("serveur distant : déclarer le coût estimé (--cout-estime, 0 si gratuit)")
    if estimated_cost < 0:
        raise ValueError("coût estimé négatif")
    if estimated_cost > 0:
        b = budget or {}
        if not b.get("payant_autorise"):
            raise GenerationRefused(f"budget mensuel à {b.get('budget', 0):g} {b.get('devise', 'EUR')} ou épuisé : "
                                    "aucune action payante (video-kit budget --definir …)")
        if estimated_cost > float(b.get("reste", 0)):
            raise GenerationRefused(f"coût estimé {estimated_cost:g} > reste du budget {b.get('reste'):g} {b.get('devise')}")
    return {"serveur_local": False, "cout_estime": float(estimated_cost), "confirmation": True}


def generate(workflow_path: Path, values: Dict[str, Any], out_dir: Path, server: str = DEFAULT_SERVER,
             estimated_cost: Optional[float] = None, currency: str = "EUR", provider: str = "ComfyUI",
             confirm: bool = False, budget: Optional[Dict[str, Any]] = None,
             record_expense: Optional[Callable[[float, str, str, str], None]] = None,
             timeout: float = 900.0, poll: float = 1.0, client: Optional[ComfyClient] = None) -> Dict[str, Any]:
    server = check_server_url(server)
    wf_raw = load_workflow(workflow_path)
    wf = fill(wf_raw, values)
    decision = authorise(server, estimated_cost, confirm, budget)
    out_dir = Path(out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    client = client or ComfyClient(server)
    wf_hash = hashlib.sha256(json.dumps(wf_raw, sort_keys=True).encode()).hexdigest()
    pid = str(uuid.uuid4())
    t0 = time.monotonic()
    sent = False
    try:
        pid = client.queue(wf, str(uuid.uuid4()), pid)
        sent = True
        entry = None
        while time.monotonic() - t0 < timeout:
            entry = client.history(pid)
            st = (entry or {}).get("status") or {}
            if entry and (st.get("completed") or st.get("status_str") in ("success", "error")):
                break
            time.sleep(poll)
        else:
            raise TimeoutError(f"pas de résultat après {timeout:g} s (prompt {pid} toujours en file ou en cours)")
        st = entry.get("status") or {}
        if st.get("status_str") == "error":
            raise RuntimeError(f"ComfyUI signale une erreur d'exécution : {json.dumps(st.get('messages', []))[-500:]}")
        items = _outputs(entry)
        if not items:
            raise RuntimeError("ComfyUI n'a produit aucun fichier (le workflow a-t-il un nœud de sortie ?)")
        files = []
        for it in items:
            dest = _free_name(out_dir, it["filename"])
            size = client.download(it, dest)
            prov = {"genere_par_ia": True, "outil": "ComfyUI", "serveur": server, "prompt_id": pid,
                    "workflow": str(Path(workflow_path).resolve()), "workflow_sha256": wf_hash, "valeurs": values,
                    "noeud": it["_node"], "type": it["_kind"], "date": now_iso(), **decision,
                    "duree_s": round(time.monotonic() - t0, 2)}
            Path(str(dest) + ".provenance.json").write_text(json.dumps(prov, indent=1, ensure_ascii=False) + "\n",
                                                            encoding="utf-8")
            files.append({"fichier": str(dest), "octets": size})
        return {"prompt_id": pid, "fichiers": files, "duree_s": round(time.monotonic() - t0, 2), **decision}
    finally:
        if sent and decision["cout_estime"] > 0 and record_expense:
            record_expense(decision["cout_estime"], currency, provider,
                           f"estimation déclarée avant l'appel (prompt {pid}) ; corriger avec la facture réelle")
