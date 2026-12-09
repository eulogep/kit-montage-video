"""Espace client local P8 (Module 12) — extension rétrocompatible de `project.json`.

Gère les clients locaux (`~/.claude/video-kit/clients.json`), les briefs, les droits des médias
(`AssetRights`), les versions de rendu (`ProjectVersion`), les commentaires horodatés / par scène /
par image (`ReviewComment`), l'état `ouvert → a_verifier → resolu` (sans jamais clore un retour
client par simple recalcul), la validation humaine et le dossier de livraison vérifié.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import Paths, atomic_write, now_iso, sha256_file
from .project import Project


def _clients_path(paths: Optional[Paths] = None) -> Path:
    return (paths or Paths()).state_dir / "clients.json"


def load_clients(paths: Optional[Paths] = None) -> Dict[str, Any]:
    p = _clients_path(paths)
    if not p.exists():
        return {"schema": 1, "clients": {}}
    return json.loads(p.read_text(encoding="utf-8"))


def save_clients(data: Dict[str, Any], paths: Optional[Paths] = None) -> None:
    p = _clients_path(paths)
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(p, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def register_client(
    client_id: str,
    nom: str,
    contact: str = "",
    notes: str = "",
    paths: Optional[Paths] = None,
) -> Dict[str, Any]:
    """Crée ou met à jour un client local sans dépendance distante."""
    cid = client_id.strip().lower().replace(" ", "-")
    if not cid or any(c in cid for c in "/\\.."):
        raise ValueError(f"identifiant client invalide : {client_id!r}")
    data = load_clients(paths)
    existing = data["clients"].get(cid, {})
    entry = {
        "client_id": cid,
        "nom": nom.strip() or existing.get("nom") or cid,
        "contact": contact.strip() or existing.get("contact", ""),
        "notes": notes.strip() or existing.get("notes", ""),
        "cree_le": existing.get("cree_le") or now_iso(),
        "modifie_le": now_iso(),
        "projets": list(existing.get("projets") or []),
    }
    data["clients"][cid] = entry
    save_clients(data, paths)
    return entry


def _ensure_client_block(proj: Project) -> Dict[str, Any]:
    ec = proj.data.setdefault("espace_client", {})
    ec.setdefault("client_id", None)
    ec.setdefault("brief", {})
    ec.setdefault("versions", [])
    ec.setdefault("commentaires", [])
    ec.setdefault("approbations", [])
    ec.setdefault("livraisons", [])
    ec.setdefault("audit_events", [])
    return ec


def _log_audit(ec: Dict[str, Any], action: str, actor: str, details: Dict[str, Any]) -> None:
    ec["audit_events"].append({
        "horodatage": now_iso(),
        "action": action,
        "acteur": actor,
        "details": details,
    })


def attach_project(
    project_dir: Path,
    client_id: str,
    objectif: str = "",
    livraison_prevue: str = "",
    notes_brief: str = "",
    paths: Optional[Paths] = None,
) -> Dict[str, Any]:
    """Associe un projet existant à un client local et enregistre son brief."""
    clients = load_clients(paths)
    if client_id not in clients["clients"]:
        raise KeyError(f"client inconnu : {client_id} (enregistrer d'abord via `video-kit client creer`)")
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    ec["client_id"] = client_id
    ec["brief"] = {
        "objectif": objectif,
        "livraison_prevue": livraison_prevue,
        "notes": notes_brief,
        "mis_a_jour_le": now_iso(),
    }
    _log_audit(ec, "attacher_client", "monteur", {"client_id": client_id, "livraison_prevue": livraison_prevue})
    proj.save()

    p_abs = str(proj.root.resolve())
    c_proj = clients["clients"][client_id].setdefault("projets", [])
    if p_abs not in c_proj:
        c_proj.append(p_abs)
        save_clients(clients, paths)
    return ec


def set_asset_rights(
    project_dir: Path,
    media_id: str,
    licence: str,
    autorise_commercial: bool = True,
    source: str = "client",
) -> Dict[str, Any]:
    """Enregistre la provenance et les droits d'exploitation d'un média du projet."""
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    target = next((m for m in proj.data.get("medias", []) if m.get("id") == media_id), None)
    if not target:
        raise KeyError(f"média {media_id!r} introuvable dans {project_dir}")
    rights = {
        "licence": licence,
        "autorise_commercial": bool(autorise_commercial),
        "source": source,
        "verifie_le": now_iso(),
    }
    target["droits"] = rights
    _log_audit(ec, "droits_media", "monteur", {"media_id": media_id, **rights})
    proj.save()
    return rights


def register_version(
    project_dir: Path,
    render_path: Path,
    label: Optional[str] = None,
    qc_report: Optional[Dict[str, Any]] = None,
    notes: str = "",
) -> Dict[str, Any]:
    """Enregistre une version de rendu (`v001`…) et marque les commentaires ouverts `a_verifier`.

    Règle critique (§26) : un nouveau rendu ne marque JAMAIS un retour client comme `resolu` ;
    seul `resolve_comment` (validation humaine) peut clore un commentaire.
    """
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    rp = Path(render_path)
    if not rp.exists():
        raise FileNotFoundError(f"rendu introuvable : {render_path}")
    ver_num = len(ec["versions"]) + 1
    ver_id = label or f"v{ver_num:03d}"
    if any(v["version"] == ver_id for v in ec["versions"]):
        raise ValueError(f"version déjà enregistrée : {ver_id}")

    qc_status = "NOT_TESTED"
    if qc_report is not None:
        if qc_report.get("statut_global"):
            qc_status = str(qc_report["statut_global"])
        else:
            qc_status = "PASS" if qc_report.get("ok") else "FAIL"

    entry = {
        "version": ver_id,
        "fichier": str(rp),
        "sha256": sha256_file(rp),
        "taille_octets": rp.stat().st_size,
        "cree_le": now_iso(),
        "qc_statut": qc_status,
        "notes": notes,
    }
    ec["versions"].append(entry)

    recheck_count = 0
    for com in ec["commentaires"]:
        if com.get("statut") == "ouvert":
            com["statut"] = "a_verifier"
            com["version_recalcul"] = ver_id
            recheck_count += 1

    _log_audit(ec, "nouvelle_version", "systeme", {"version": ver_id, "commentaires_a_verifier": recheck_count, "qc_statut": qc_status})
    proj.save()
    return {**entry, "commentaires_passes_a_verifier": recheck_count}


def add_comment(
    project_dir: Path,
    version: str,
    author: str,
    text: str,
    timestamp_s: Optional[float] = None,
    scene: Optional[str] = None,
    frame: Optional[int] = None,
    is_correction: bool = True,
) -> Dict[str, Any]:
    """Ajoute un commentaire horodaté / par scène / par image sur une version du projet."""
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    if not any(v["version"] == version for v in ec["versions"]):
        raise KeyError(f"version inconnue : {version}")
    cid = f"c{len(ec['commentaires']) + 1:03d}"
    com = {
        "comment_id": cid,
        "version": version,
        "auteur": author.strip() or "client",
        "texte": text.strip(),
        "timestamp_s": float(timestamp_s) if timestamp_s is not None else None,
        "scene": scene,
        "image": int(frame) if frame is not None else None,
        "demande_correction": bool(is_correction),
        "statut": "ouvert" if is_correction else "note",
        "cree_le": now_iso(),
        "resolu_le": None,
        "resolu_par": None,
        "note_resolution": None,
    }
    ec["commentaires"].append(com)
    _log_audit(ec, "ajout_commentaire", com["auteur"], {"comment_id": cid, "version": version, "statut": com["statut"]})
    proj.save()
    return com


def resolve_comment(
    project_dir: Path,
    comment_id: str,
    reviewer: str,
    resolution_note: str = "",
) -> Dict[str, Any]:
    """Clôt explicitement un retour après vérification humaine."""
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    com = next((c for c in ec["commentaires"] if c["comment_id"] == comment_id), None)
    if not com:
        raise KeyError(f"commentaire introuvable : {comment_id}")
    if not reviewer.strip():
        raise ValueError("le nom du validateur humain est obligatoire")
    com["statut"] = "resolu"
    com["resolu_le"] = now_iso()
    com["resolu_par"] = reviewer.strip()
    com["note_resolution"] = resolution_note.strip()
    _log_audit(ec, "resolution_commentaire", reviewer.strip(), {"comment_id": comment_id})
    proj.save()
    return com


def approve_version(
    project_dir: Path,
    version: str,
    approver: str,
    commercial_delivery: bool = True,
) -> Dict[str, Any]:
    """Valide officiellement une version pour livraison si retours, QC et droits sont conformes."""
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    ver = next((v for v in ec["versions"] if v["version"] == version), None)
    if not ver:
        raise KeyError(f"version inconnue : {version}")
    if not approver.strip():
        raise ValueError("identifiant du validateur humain requis")

    pending = [c["comment_id"] for c in ec["commentaires"] if c.get("statut") in ("ouvert", "a_verifier")]
    if pending:
        raise ValueError(f"approbation refusée : commentaire(s) non résolu(s) : {', '.join(pending)}")
    if ver.get("qc_statut") == "FAIL":
        raise ValueError(f"approbation refusée : contrôle qualité FAIL sur {version}")

    if commercial_delivery:
        missing_rights = [
            m.get("id")
            for m in proj.data.get("medias", [])
            if not (m.get("droits") or {}).get("autorise_commercial")
        ]
        if missing_rights:
            raise ValueError(
                "approbation commerciale refusée : droits commerciaux manquants ou non vérifiés pour "
                + ", ".join(str(x) for x in missing_rights)
            )

    app = {
        "version": version,
        "approuve_par": approver.strip(),
        "usage_commercial": bool(commercial_delivery),
        "horodatage": now_iso(),
        "sha256": ver["sha256"],
    }
    ec["approbations"].append(app)
    _log_audit(ec, "approbation_version", approver.strip(), app)
    proj.save()
    return app


def create_delivery_bundle(
    project_dir: Path,
    version: str,
    dest_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Assemble le dossier de livraison final à partir d'une version explicitement approuvée."""
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    ver = next((v for v in ec["versions"] if v["version"] == version), None)
    if not ver:
        raise KeyError(f"version inconnue : {version}")
    app = next((a for a in reversed(ec["approbations"]) if a["version"] == version), None)
    if not app:
        raise ValueError(f"livraison refusée : la version {version} n'a pas encore été approuvée humainement")

    src_render = Path(ver["fichier"])
    if not src_render.exists():
        raise FileNotFoundError(f"fichier rendu absent : {src_render}")
    actual_hash = sha256_file(src_render)
    if actual_hash != ver["sha256"]:
        raise ValueError(f"intégrité compromise : SHA-256 modifiée pour {src_render}")

    bundle_dir = Path(dest_dir) if dest_dir else (proj.root / "gold" / f"livraison-{version}")
    bundle_dir.mkdir(parents=True, exist_ok=True)
    target_render = bundle_dir / src_render.name
    shutil.copy2(src_render, target_render)

    manifest = {
        "schema": 1,
        "projet": proj.data.get("nom"),
        "client_id": ec.get("client_id"),
        "version": version,
        "fichier_principal": target_render.name,
        "sha256": actual_hash,
        "approbation": app,
        "qc_statut": ver.get("qc_statut"),
        "droits_medias": [
            {"id": m.get("id"), "fichier": m.get("nom") or m.get("chemin"), "droits": m.get("droits")}
            for m in proj.data.get("medias", [])
        ],
        "livre_le": now_iso(),
    }
    mf_path = bundle_dir / "manifest-livraison.json"
    atomic_write(mf_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    deliv = {
        "version": version,
        "dossier": str(bundle_dir),
        "manifest": str(mf_path),
        "sha256": actual_hash,
        "livre_le": manifest["livre_le"],
    }
    ec["livraisons"].append(deliv)
    _log_audit(ec, "livraison", app["approuve_par"], deliv)
    proj.save()
    return deliv


def workspace_summary(project_dir: Path) -> Dict[str, Any]:
    proj = Project(project_dir).load()
    ec = _ensure_client_block(proj)
    return {
        "projet": proj.data.get("nom"),
        "dossier": str(proj.root),
        "client_id": ec.get("client_id"),
        "brief": ec.get("brief"),
        "nb_medias": len(proj.data.get("medias", [])),
        "nb_versions": len(ec["versions"]),
        "commentaires_ouverts": sum(1 for c in ec["commentaires"] if c.get("statut") in ("ouvert", "a_verifier")),
        "approbations": ec["approbations"],
        "livraisons": ec["livraisons"],
    }
