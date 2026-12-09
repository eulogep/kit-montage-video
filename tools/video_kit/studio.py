"""Studio interactif local P8 (`video-kit studio`) — serveur loopback 127.0.0.1 sécurisé.

Architecture (§25) :
  - `dashboard.py` reste 100 % statique sans JS ; `studio.py` fournit une interface web locale
    autonome (zéro CDN) branchée directement sur le noyau Python (`planner`, `reliability`,
    `editing`, `audio`, `enhance`, `beatsync`, `qc`, `workspace`, `memory`, `workflows`).
  - Parcours complet 10 étapes pour Imran avec Undo/Redo éditorial (jamais sur `raw/`), libellés
    métier simples, paramètres avancés dépliables, contrastes WCAG AA >= 4,5:1 (sombre & clair),
    `prefers-reduced-motion` et raccourcis clavier (`Espace`, `J`/`K`/`L`, `M`, `/`, `Ctrl+Z`).
  - Sécurité : liaison stricte `127.0.0.1`, jeton CSRF aléatoire `X-Video-Kit-Token` par session,
    contrôle d'en-tête `Host` / `Origin`, lecture vidéo `Range` restreinte aux médias dans le
    périmètre des projets enregistrés (anti path-traversal et liens symboliques).
"""
from __future__ import annotations

import hmac
import html
import json
import mimetypes
import os
import re
import secrets
import shutil
import tempfile
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from . import (
    __version__,
    audio,
    beatsync,
    dashboard,
    editing,
    enhance,
    planner,
    qc,
    reliability,
    timeline,
    workflows,
    workspace,
)
from .core import Paths, atomic_write, now_iso, run, trusted_which
from .memory import Memory
from .project import Project


# Palettes injectées directement dans le CSS de Studio et vérifiées mathématiquement WCAG AA >= 4,5:1
STUDIO_THEME_PALETTES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0F172A",
        "surface": "#1E293B",
        "border": "#334155",
        "fg": "#F8FAFC",
        "muted": "#CBD5E1",
        "accent": "#38BDF8",
        "btn_fg": "#0B1120",
        "ok": "#4ADE80",
        "warn": "#FBBF24",
        "err": "#F87171",
    },
    "light": {
        "bg": "#F8FAFC",
        "surface": "#FFFFFF",
        "border": "#CBD5E1",
        "fg": "#0F172A",
        "muted": "#334155",
        "accent": "#0369A1",
        "btn_fg": "#FFFFFF",
        "ok": "#15803D",
        "warn": "#92400E",
        "err": "#B91C1C",
    },
}


def _resolve_safe_media_path(raw_path: str, allowed_roots: List[Path]) -> Optional[Path]:
    """Vérifie qu'un média demandé appartient strictement à un dossier autorisé."""
    if not raw_path or "\x00" in raw_path:
        return None
    try:
        target = Path(raw_path).resolve(strict=True)
    except OSError:
        return None
    if not target.is_file():
        return None
    for root in allowed_roots:
        try:
            r_res = root.resolve(strict=True)
        except OSError:
            continue
        if target == r_res or r_res in target.parents:
            return target
    return None


def _resolve_safe_project_target(raw_project: str, allowed_roots: List[Path], must_exist: bool = True) -> Optional[Path]:
    """Vérifie qu'un dossier projet est inclus dans les racines autorisées (ou égal à une racine autorisée)."""
    if not raw_project or "\x00" in raw_project:
        return None
    try:
        cand = Path(raw_project).expanduser().resolve(strict=must_exist)
    except OSError:
        return None
    for root in allowed_roots:
        try:
            r_res = root.resolve(strict=True)
        except OSError:
            continue
        if cand == r_res or r_res in cand.parents:
            return cand
    return None


# ---------------------------------------------------------------------------- Historique Undo/Redo éditorial
def _history_file(proj_dir: Path) -> Path:
    return proj_dir / "silver" / ".studio-history" / "history.json"


def _capture_snapshot(proj_dir: Path, label: str) -> Dict[str, Any]:
    proj_json = (proj_dir / "project.json").read_text(encoding="utf-8")
    timelines: Dict[str, str] = {}
    silver = proj_dir / "silver"
    if silver.is_dir():
        for f in sorted(silver.glob("*.timeline.json")):
            timelines[f.name] = f.read_text(encoding="utf-8")
    return {"label": label, "date": now_iso(), "project_json": proj_json, "timelines": timelines}


def _restore_snapshot(proj_dir: Path, snap: Dict[str, Any]) -> None:
    """Restaure `project.json` et les timelines dans `silver/` (ne touche jamais `raw/`)."""
    atomic_write(proj_dir / "project.json", snap["project_json"])
    silver = proj_dir / "silver"
    silver.mkdir(parents=True, exist_ok=True)
    wanted = snap.get("timelines") or {}
    for existing in list(silver.glob("*.timeline.json")):
        if existing.name not in wanted:
            existing.unlink()
    for name, content in wanted.items():
        atomic_write(silver / name, content)


def _push_undo_snapshot(proj_dir: Path, label: str) -> None:
    hf = _history_file(proj_dir)
    data = {"undo": [], "redo": []}
    if hf.is_file():
        try:
            data = json.loads(hf.read_text(encoding="utf-8"))
        except Exception:
            data = {"undo": [], "redo": []}
    data["undo"].append(_capture_snapshot(proj_dir, label))
    data["undo"] = data["undo"][-20:]
    data["redo"] = []
    atomic_write(hf, json.dumps(data, ensure_ascii=False))


def undo_project_action(proj_dir: Path) -> Dict[str, Any]:
    hf = _history_file(proj_dir)
    if not hf.is_file():
        raise ValueError("aucune action annulable dans l'historique")
    data = json.loads(hf.read_text(encoding="utf-8"))
    if not data.get("undo"):
        raise ValueError("pile d'annulation vide")
    cur = _capture_snapshot(proj_dir, "avant_undo")
    snap = data["undo"].pop()
    cur["label"] = snap.get("label", "action")
    data.setdefault("redo", []).append(cur)
    _restore_snapshot(proj_dir, snap)
    atomic_write(hf, json.dumps(data, ensure_ascii=False))
    return {"annule": snap.get("label"), "undo_restants": len(data["undo"]), "redo_disponibles": len(data["redo"])}


def redo_project_action(proj_dir: Path) -> Dict[str, Any]:
    hf = _history_file(proj_dir)
    if not hf.is_file():
        raise ValueError("aucune action à rétablir dans l'historique")
    data = json.loads(hf.read_text(encoding="utf-8"))
    if not data.get("redo"):
        raise ValueError("pile de rétablissement vide")
    cur = _capture_snapshot(proj_dir, "avant_redo")
    snap = data["redo"].pop()
    cur["label"] = snap.get("label", "action")
    data.setdefault("undo", []).append(cur)
    _restore_snapshot(proj_dir, snap)
    atomic_write(hf, json.dumps(data, ensure_ascii=False))
    return {"retabli": snap.get("label"), "undo_restants": len(data["undo"]), "redo_disponibles": len(data["redo"])}


def _render_studio_html(token: str) -> str:
    tok = html.escape(token, quote=True)
    ver = html.escape(__version__)
    dk = STUDIO_THEME_PALETTES["dark"]
    lt = STUDIO_THEME_PALETTES["light"]
    return f"""<!doctype html>
<html lang="fr" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="vk-token" content="{tok}">
<title>Video Agent OS Studio ({ver})</title>
<style>
  :root {{
    --bg: {dk['bg']}; --surface: {dk['surface']}; --border: {dk['border']};
    --fg: {dk['fg']}; --muted: {dk['muted']}; --accent: {dk['accent']};
    --btn-fg: {dk['btn_fg']}; --ok: {dk['ok']}; --warn: {dk['warn']}; --err: {dk['err']};
  }}
  [data-theme="light"] {{
    --bg: {lt['bg']}; --surface: {lt['surface']}; --border: {lt['border']};
    --fg: {lt['fg']}; --muted: {lt['muted']}; --accent: {lt['accent']};
    --btn-fg: {lt['btn_fg']}; --ok: {lt['ok']}; --warn: {lt['warn']}; --err: {lt['err']};
  }}
  * {{ box-sizing: border-box; }}
  body {{ display: flex; flex-direction: column; min-height: 100vh; margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--fg); line-height: 1.45; }}
  @media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
  header {{ display: flex; justify-content: space-between; align-items: center; padding: 12px 20px; border-bottom: 1px solid var(--border); background: var(--surface); gap: 12px; flex-wrap: wrap; }}
  h1 {{ font-size: 1.05rem; margin: 0; }}
  .badge {{ font-size: .78rem; padding: 3px 8px; border-radius: 999px; border: 1px solid var(--border); color: var(--muted); }}
  main {{ flex: 1; display: grid; grid-template-columns: 310px 1fr 340px; gap: 14px; padding: 14px; width: 100%; max-width: 1480px; margin: 0 auto; }}
  @media (max-width: 1024px) {{ main {{ grid-template-columns: 1fr; }} }}
  section.card {{ display: flex; flex-direction: column; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }}
  .grow {{ flex: 1; }}
  .shortcuts {{ white-space: nowrap; }}
  @media (max-width: 1180px) {{ .shortcuts {{ display: none; }} }}
  .player-empty {{ display: flex; align-items: center; justify-content: center; text-align: center; width: 100%; min-height: 160px; border: 1px dashed var(--border); border-radius: 8px; color: var(--muted); font-size: .88rem; padding: 12px; }}
  .player-wrap video {{ display: none; }}
  .player-wrap.has-media video {{ display: block; }}
  .player-wrap.has-media .player-empty {{ display: none; }}
  .author-row label {{ margin-top: 0; align-self: center; }}
  h2 {{ font-size: .95rem; margin: 0 0 10px 0; }}
  label {{ display: block; font-size: .82rem; color: var(--muted); margin-top: 8px; }}
  input, select, textarea, button {{ font: inherit; color: var(--fg); background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; }}
  input, select, textarea {{ width: 100%; }}
  button {{ cursor: pointer; background: var(--surface); font-weight: 600; }}
  button.primary {{ background: var(--accent); color: var(--btn-fg); border-color: transparent; }}
  button:focus-visible, input:focus-visible, select:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
  .row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }}
  .list-item {{ padding: 8px; border: 1px solid var(--border); border-radius: 6px; margin-top: 6px; font-size: .85rem; }}
  .list-item button {{ padding: 4px 8px; font-size: .78rem; margin-top: 4px; }}
  video {{ width: 100%; max-height: 360px; background: #000; border-radius: 8px; }}
  pre.log {{ flex: 1; min-height: 120px; background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 10px; font-size: .8rem; overflow: auto; max-height: 50vh; white-space: pre-wrap; margin-bottom: 0; }}
  .status-banner {{ font-size: .82rem; padding: 6px 10px; border-radius: 6px; border: 1px solid var(--border); background: var(--bg); color: var(--muted); margin-top: 8px; }}
  .ok {{ color: var(--ok); }} .warn {{ color: var(--warn); }} .err {{ color: var(--err); }}
  .kbd {{ font-family: monospace; font-size: .75rem; padding: 1px 5px; border: 1px solid var(--border); border-radius: 4px; }}
</style>
</head>
<body>
<header>
  <div>
    <h1>Video Agent OS Studio <span class="badge">v{ver} · Local-first · Budget 0 € par défaut</span></h1>
  </div>
  <div class="row" style="margin-top:0">
    <span class="badge shortcuts">Raccourcis : <span class="kbd">Espace</span>/<span class="kbd">J</span>/<span class="kbd">K</span>/<span class="kbd">L</span> vidéo · <span class="kbd">M</span> son · <span class="kbd">/</span> demande · <span class="kbd">Ctrl+Z</span> annuler</span>
    <button type="button" id="undoBtn">Annuler</button>
    <button type="button" id="redoBtn">Rétablir</button>
    <button type="button" id="themeBtn" aria-label="Basculer thème clair ou sombre">Thème</button>
  </div>
</header>
<main>
  <section class="card" aria-label="Projets et médias">
    <h2>1. Projets, Import &amp; Proxys</h2>
    <div class="row">
      <button type="button" id="refreshBtn">Actualiser</button>
    </div>
    <div id="projectsList" aria-live="polite"><p class="badge">Chargement…</p></div>
    <p id="projectsHint" style="font-size:.8rem;color:var(--muted);margin:6px 0 0 0">Liste = projets déjà vus par le kit (« video-kit tableau »). Vos dossiers ailleurs n'y figurent qu'une fois créés ou importés comme projet.</p>
    <label for="projectSelect">Projet actif</label>
    <select id="projectSelect"></select>
    <div class="row">
      <button type="button" id="proxyBtn" title="Générer une copie légère dans bronze/ pour lire sans saccade">Créer un proxy léger</button>
    </div>
    <div id="mediaList"></div>
    <details style="margin-top:10px">
      <summary style="cursor:pointer;font-size:.85rem;color:var(--muted)">Nouveau projet / Importer un rush</summary>
      <label for="newProjDir">Dossier du nouveau projet</label>
      <input id="newProjDir" type="text" placeholder="/chemin/autorise/mon-projet">
      <label for="newProjName">Nom du projet</label>
      <input id="newProjName" type="text" placeholder="Campagne client">
      <div class="row"><button type="button" id="createProjBtn">Créer projet</button></div>
      <label for="importMediaPath">Chemin du rush local à importer</label>
      <input id="importMediaPath" type="text" placeholder="/chemin/autorise/rush.mp4">
      <div class="row"><button type="button" id="importMediaBtn">Importer dans raw/</button></div>
    </details>
  </section>

  <section class="card" aria-label="Assistant et Prévisualisation">
    <h2>2. Intention créative &amp; Prévisualisation</h2>
    <label for="intentInput">Que voulez-vous faire sur ce média ? (touche <span class="kbd">/</span>)</label>
    <div class="row">
      <input id="intentInput" type="text" placeholder="Ex : couper les silences sans abîmer l'original">
      <button type="button" class="primary" id="planBtn">Préparer le plan</button>
    </div>
    <div class="row">
      <button type="button" id="silencesBtn" title="Supprimer les blancs trop longs dans silver/">Couper les silences</button>
      <button type="button" id="cleanAudioBtn" title="Débruiter et normaliser à -14 LUFS dans gold/">Nettoyer le son</button>
      <button type="button" id="enhancePrevBtn" title="Réduit le bruit de l'image, ajuste légèrement le contraste et la netteté sur 3 secondes ; copie dans silver/, l'original n'est pas touché">Aperçu image nettoyée (3 s)</button>
      <button type="button" id="qcBtn" title="Vérifier lisibilité, durée, sonie et format">Contrôle qualité</button>
    </div>
    <details style="margin-top:8px">
      <summary style="cursor:pointer;font-size:.85rem;color:var(--muted)">Paramètres avancés (preset QC, synchro musicale)</summary>
      <label for="presetSelect">Preset de livraison</label>
      <select id="presetSelect"><option value="youtube">YouTube (16:9)</option><option value="shorts">Shorts (9:16)</option><option value="tiktok">TikTok (9:16)</option></select>
    </details>
    <div id="statusBanner" class="status-banner" role="status" aria-live="polite">Prêt. Sélectionnez un projet ou un média pour commencer.</div>
    <div id="playerWrap" class="player-wrap" style="margin-top:10px">
      <div class="player-empty">Aucun média sélectionné : cliquez « Prévisualiser » sur un média du projet (colonne 1).</div>
      <video id="player" controls preload="metadata"></video>
    </div>
    <h2 style="margin-top:12px">Résultat de la dernière opération</h2>
    <pre id="outputLog" class="log" aria-live="polite">Aucune opération exécutée pour l'instant.</pre>
  </section>

  <section class="card" aria-label="Retours client, validation et budget">
    <h2>3. Retours, Validation &amp; Livraison</h2>
    <div id="budgetBox" class="list-item">Budget : chargement…</div>
    <label for="commentText">Ajouter une note au timecode actuel du lecteur</label>
    <input id="commentText" type="text" placeholder="Ex : baisser la musique ici">
    <div class="row author-row">
      <label for="commentAuthor">Votre nom</label>
      <input id="commentAuthor" type="text" value="Imran" style="max-width:140px">
      <button type="button" id="addCommentBtn">Noter au timecode</button>
    </div>
    <div class="row">
      <button type="button" id="approveBtn">Approuver version</button>
      <button type="button" class="primary" id="deliverBtn">Préparer livraison</button>
    </div>
    <h2 style="margin-top:12px">Retours</h2>
    <div id="commentsList" class="grow"><p class="badge">Aucun retour pour l'instant.</p></div>
  </section>
</main>
<script>
(() => {{
  const params = new URLSearchParams(window.location.search);
  const urlTheme = params.get('theme');
  if (urlTheme === 'light' || urlTheme === 'dark') {{
    document.documentElement.setAttribute('data-theme', urlTheme);
  }}
  const TOKEN = document.querySelector('meta[name="vk-token"]').content;
  const out = document.getElementById('outputLog');
  const statusEl = document.getElementById('statusBanner');
  const player = document.getElementById('player');
  const projSel = document.getElementById('projectSelect');
  const mediaList = document.getElementById('mediaList');
  const projectsList = document.getElementById('projectsList');
  const commentsList = document.getElementById('commentsList');
  const budgetBox = document.getElementById('budgetBox');
  let state = {{ projects: [], currentMedia: null, currentVersion: null }};

  function setStatus(msg) {{ statusEl.textContent = msg; }}
  const eur = n => Number(n || 0).toLocaleString('fr-FR', {{ style: 'currency', currency: 'EUR' }});
  function fmtTc(sec) {{
    const t = Math.round(Math.max(0, Number(sec) || 0) * 10);
    const m = Math.floor(t / 600), r = t - m * 600;
    return m + ':' + String(Math.floor(r / 10)).padStart(2, '0') + ',' + (r % 10);
  }}
  const STATUTS = {{ ouvert: 'À corriger', a_verifier: 'À vérifier', resolu: 'Résolu', note: 'Note' }};
  function authorName() {{ return document.getElementById('commentAuthor').value.trim() || 'Imran'; }}
  const playerWrap = document.getElementById('playerWrap');
  function show(obj) {{
    out.textContent = typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2);
  }}

  async function api(path, body) {{
    const opts = body ? {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json', 'X-Video-Kit-Token': TOKEN }},
      body: JSON.stringify(body)
    }} : {{ method: 'GET' }};
    const r = await fetch(path, opts);
    const data = await r.json();
    if (!r.ok) throw new Error(data.erreur || ('HTTP ' + r.status));
    return data;
  }}

  async function loadWorkspace() {{
    const projDir = projSel.value;
    commentsList.innerHTML = '<p class="badge">Aucun retour pour l’instant.</p>';
    mediaList.innerHTML = '';
    if (!projDir) return;
    try {{
      const ws = await api('/api/workspace?project=' + encodeURIComponent(projDir));
      const pdata = ws.projet_detail || {{}};
      const medias = pdata.medias || [];
      if (!medias.length) {{
        mediaList.innerHTML = '<p class="badge">Aucun média importé dans ce projet.</p>';
      }}
      medias.forEach(m => {{
        const div = document.createElement('div');
        div.className = 'list-item';
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.textContent = 'Prévisualiser ' + (m.id || m.nom_origine || m.nom || m.chemin);
        btn.onclick = () => {{
          state.currentMedia = m.chemin_absolu || m.chemin;
          playerWrap.classList.add('has-media');
          player.src = '/api/media?project=' + encodeURIComponent(projDir) + '&path=' + encodeURIComponent(state.currentMedia);
          setStatus('Média actif : ' + (m.nom_origine || m.id));
        }};
        div.textContent = (m.id || '') + ' — ' + (m.nom_origine || m.nom || m.chemin || '') + ' ';
        div.appendChild(btn);
        mediaList.appendChild(div);
      }});
      const ec = pdata.espace_client || {{}};
      const vers = ec.versions || [];
      state.currentVersion = vers.length ? vers[vers.length - 1].version : null;
      const coms = ec.commentaires || [];
      if (coms.length) commentsList.innerHTML = '';
      coms.forEach(c => {{
        const div = document.createElement('div');
        div.className = 'list-item';
        const tc = c.timestamp_s != null ? (' · ' + fmtTc(c.timestamp_s)) : '';
        div.textContent = `${{STATUTS[c.statut] || c.statut}}${{tc}} — ${{c.auteur}} : ${{c.texte}} `;
        if (c.statut !== 'resolu') {{
          const rbtn = document.createElement('button');
          rbtn.type = 'button';
          rbtn.textContent = 'Marquer résolu';
          rbtn.onclick = async () => {{
            try {{
              show(await api('/api/workspace/resolve', {{ project: projDir, comment_id: c.comment_id, validateur: authorName() }}));
              await loadWorkspace();
            }} catch (e) {{ show('Erreur : ' + e.message); }}
          }};
          div.appendChild(rbtn);
        }}
        commentsList.appendChild(div);
      }});
    }} catch (e) {{ show('Erreur espace client : ' + e.message); }}
  }}

  async function refreshAll() {{
    try {{
      const s = await api('/api/state');
      state.projects = s.projets || [];
      const b = s.budget || {{}};
      budgetBox.textContent = `Budget du mois : ${{eur(b.depense)}} dépensés sur ${{eur(b.budget)}} (reste ${{eur(b.reste)}})`;
      projectsList.innerHTML = state.projects.length ? '' : '<p class="badge">Aucun projet connu. Créez-en un ci-dessous, ou lancez « video-kit projet creer » puis Actualiser.</p>';
      const prev = projSel.value;
      projSel.innerHTML = '';
      state.projects.forEach(p => {{
        const opt = document.createElement('option');
        opt.value = p.dossier; opt.textContent = p.nom + ' (' + p.medias + ' médias)';
        projSel.appendChild(opt);
      }});
      if (prev && state.projects.some(p => p.dossier === prev)) projSel.value = prev;
      await loadWorkspace();
    }} catch (e) {{ show('Erreur : ' + e.message); }}
  }}

  async function runStep(label, fn) {{
    setStatus(label + ' en cours…');
    try {{
      const res = await fn();
      show(res);
      setStatus(label + ' terminé.');
      await refreshAll();
    }} catch (e) {{
      show('Erreur : ' + e.message);
      setStatus('Erreur : ' + e.message);
    }}
  }}

  document.getElementById('refreshBtn').onclick = refreshAll;
  projSel.onchange = loadWorkspace;
  document.getElementById('themeBtn').onclick = () => {{
    const cur = document.documentElement.getAttribute('data-theme');
    document.documentElement.setAttribute('data-theme', cur === 'dark' ? 'light' : 'dark');
  }};

  document.getElementById('createProjBtn').onclick = () => runStep('Création projet', () =>
    api('/api/projects/create', {{
      dossier: document.getElementById('newProjDir').value.trim(),
      nom: document.getElementById('newProjName').value.trim() || 'Nouveau projet'
    }})
  );
  document.getElementById('importMediaBtn').onclick = () => runStep('Import média', () =>
    api('/api/projects/import', {{
      project: projSel.value,
      source: document.getElementById('importMediaPath').value.trim()
    }})
  );
  document.getElementById('proxyBtn').onclick = () => {{
    if (!projSel.value || !state.currentMedia) return show('Sélectionnez un média.');
    return runStep('Création proxy', () => api('/api/actions/proxy', {{ project: projSel.value, media: state.currentMedia }}));
  }};
  document.getElementById('planBtn').onclick = () => {{
    const intent = document.getElementById('intentInput').value.trim();
    if (!intent) return show('Saisissez une demande.');
    return runStep('Planification', () => api('/api/plan', {{ intent }}));
  }};
  document.getElementById('silencesBtn').onclick = () => {{
    if (!projSel.value || !state.currentMedia) return show('Sélectionnez un média dans un projet.');
    return runStep('Découpe silences', () => api('/api/actions/silences', {{ project: projSel.value, media: state.currentMedia }}));
  }};
  document.getElementById('cleanAudioBtn').onclick = () => {{
    if (!projSel.value || !state.currentMedia) return show('Sélectionnez un média.');
    return runStep('Nettoyage son', () => api('/api/actions/clean-audio', {{ project: projSel.value, media: state.currentMedia }}));
  }};
  document.getElementById('enhancePrevBtn').onclick = () => {{
    if (!projSel.value || !state.currentMedia) return show('Sélectionnez un média.');
    return runStep('Aperçu image nettoyée', () => api('/api/actions/enhance-preview', {{ project: projSel.value, media: state.currentMedia }}));
  }};
  document.getElementById('qcBtn').onclick = () => {{
    if (!state.currentMedia) return show('Sélectionnez un média.');
    return runStep('Contrôle qualité', () => api('/api/actions/qc', {{ media: state.currentMedia, preset: document.getElementById('presetSelect').value }}));
  }};
  document.getElementById('addCommentBtn').onclick = () => {{
    const txt = document.getElementById('commentText').value.trim();
    if (!projSel.value || !txt) return show('Sélectionnez un projet et écrivez un retour.');
    document.getElementById('commentText').value = '';
    return runStep('Ajout retour', () => api('/api/workspace/comment', {{
      project: projSel.value,
      auteur: authorName(),
      texte: txt,
      timestamp_s: player.currentTime || 0
    }}));
  }};
  document.getElementById('approveBtn').onclick = () => {{
    if (!projSel.value || !state.currentVersion) return show('Aucune version enregistrée à approuver.');
    return runStep('Approbation', () => api('/api/workspace/approve', {{
      project: projSel.value, version: state.currentVersion, validateur: authorName(), commercial: false
    }}));
  }};
  document.getElementById('deliverBtn').onclick = () => {{
    if (!projSel.value || !state.currentVersion) return show('Aucune version prête à livrer.');
    return runStep('Livraison', () => api('/api/workspace/deliver', {{ project: projSel.value, version: state.currentVersion }}));
  }};
  document.getElementById('undoBtn').onclick = () => {{
    if (!projSel.value) return show('Aucun projet sélectionné.');
    return runStep('Annulation', () => api('/api/workspace/undo', {{ project: projSel.value }}));
  }};
  document.getElementById('redoBtn').onclick = () => {{
    if (!projSel.value) return show('Aucun projet sélectionné.');
    return runStep('Rétablissement', () => api('/api/workspace/redo', {{ project: projSel.value }}));
  }};

  document.addEventListener('keydown', e => {{
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {{
      e.preventDefault();
      if (e.shiftKey) document.getElementById('redoBtn').click();
      else document.getElementById('undoBtn').click();
    }} else if (e.key === '/' && document.activeElement.tagName !== 'INPUT') {{
      e.preventDefault(); document.getElementById('intentInput').focus();
    }} else if (document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'TEXTAREA') {{
      if (e.key === ' ' || e.key.toLowerCase() === 'k') {{ e.preventDefault(); player.paused ? player.play() : player.pause(); }}
      else if (e.key.toLowerCase() === 'j') {{ player.currentTime = Math.max(0, player.currentTime - 5); }}
      else if (e.key.toLowerCase() === 'l') {{ player.currentTime = player.currentTime + 5; }}
      else if (e.key.toLowerCase() === 'm') {{ player.muted = !player.muted; }}
    }}
  }});

  refreshAll();
}})();
</script>
</body>
</html>
"""


class StudioServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        host: str,
        port: int,
        token: str,
        paths: Optional[Paths] = None,
        extra_roots: Tuple[Path, ...] = (),
    ):
        self.token = token
        self.paths = paths or Paths()
        self.extra_roots = tuple(Path(r).expanduser() for r in extra_roots)
        self.expected_hosts: set = set()
        super().__init__((host, port), StudioHandler)
        actual_port = self.server_address[1]
        self.expected_hosts = {f"127.0.0.1:{actual_port}", f"localhost:{actual_port}", "127.0.0.1", "localhost"}

    def registered_project_roots(self) -> List[Path]:
        col = dashboard.collect(paths=self.paths, roots=self.extra_roots, integrite=False, remember_found=False)
        roots = [Path(p["dossier"]) for p in col.get("projets", []) if p.get("dossier")]
        for r in self.extra_roots:
            if (r / "project.json").exists() and r not in roots:
                roots.append(r)
        return roots

    def allowed_roots(self) -> List[Path]:
        """Toutes les racines autorisées (projets enregistrés + dossiers `--dossier`)."""
        seen: List[Path] = []
        for cand in list(self.registered_project_roots()) + list(self.extra_roots):
            try:
                r = cand.resolve(strict=True)
            except OSError:
                continue
            if r not in seen:
                seen.append(r)
        return seen


class StudioHandler(BaseHTTPRequestHandler):
    server: StudioServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _check_loopback_headers(self, require_csrf: bool = False) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in self.server.expected_hosts:
            self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "Host non autorisé (loopback requis)"})
            return False
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin:
            parsed = urlparse(origin)
            if parsed.hostname not in ("127.0.0.1", "localhost"):
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "Origin non loopback refusée"})
                return False
        if require_csrf:
            tok = self.headers.get("X-Video-Kit-Token") or ""
            if not hmac.compare_digest(tok, self.server.token):
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "jeton CSRF X-Video-Kit-Token manquant ou invalide"})
                return False
        return True

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 1_048_576:
            raise ValueError("corps JSON vide ou trop volumineux")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _require_project(self, proj_raw: str) -> Optional[Path]:
        allowed = self.server.registered_project_roots()
        p_res = _resolve_safe_project_target(proj_raw, allowed, must_exist=True)
        if not p_res or not (p_res / "project.json").exists():
            self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "projet hors périmètre autorisé"})
            return None
        return p_res

    def do_GET(self) -> None:
        if not self._check_loopback_headers(require_csrf=False):
            return
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = _render_studio_html(self.server.token).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/state":
            col = dashboard.collect(paths=self.server.paths, roots=self.server.extra_roots, integrite=False, remember_found=False)
            mem = Memory(self.server.paths)
            try:
                budget = mem.budget_status()
            finally:
                mem.close()
            self._send_json(HTTPStatus.OK, {
                "version": __version__,
                "projets": col.get("projets", []),
                "films": col.get("films", []),
                "actions": col.get("actions", []),
                "budget": budget,
            })
            return
        if parsed.path == "/api/workspace":
            qs = parse_qs(parsed.query)
            p_resolved = self._require_project((qs.get("project") or [""])[0])
            if not p_resolved:
                return
            proj = Project(p_resolved).load()
            for m in proj.data.get("medias", []):
                try:
                    m["chemin_absolu"] = str(proj.media_path(m).resolve())
                except Exception:
                    m["chemin_absolu"] = ""
            self._send_json(HTTPStatus.OK, {"projet_detail": proj.data})
            return
        if parsed.path == "/api/media":
            qs = parse_qs(parsed.query)
            p_raw = (qs.get("path") or [""])[0]
            safe = _resolve_safe_media_path(p_raw, self.server.registered_project_roots())
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "accès média refusé hors projet autorisé"})
                return
            size = safe.stat().st_size
            ctype, _ = mimetypes.guess_type(str(safe))
            ctype = ctype or "application/octet-stream"
            rng = self.headers.get("Range")
            if rng:
                m = re.match(r"bytes=(\d+)-(\d*)", rng.strip())
                if m:
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                    end = min(end, size - 1)
                    if start > end or start >= size:
                        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                        self.end_headers()
                        return
                    length = end - start + 1
                    with safe.open("rb") as fh:
                        fh.seek(start)
                        chunk = fh.read(length)
                    self.send_response(HTTPStatus.PARTIAL_CONTENT)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                    return
            data = safe.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            self.wfile.write(data)
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"erreur": "route inconnue"})

    def do_POST(self) -> None:
        if not self._check_loopback_headers(require_csrf=True):
            return
        parsed = urlparse(self.path)
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/projects/create":
            raw_dir = str(body.get("dossier") or "").strip()
            name = str(body.get("nom") or "Nouveau projet").strip()
            target = _resolve_safe_project_target(raw_dir, self.server.allowed_roots(), must_exist=False)
            if not target:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "dossier projet hors des racines autorisées (--dossier)"})
                return
            try:
                proj = Project.create(target, name, fps=body.get("fps"), brand=body.get("marque"))
                dashboard.register(proj.root, "projet", paths=self.server.paths)
                self._send_json(HTTPStatus.OK, {"projet": str(proj.root), "nom": proj.data["nom"]})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/projects/import":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            src_safe = _resolve_safe_media_path(str(body.get("source") or ""), self.server.allowed_roots())
            if not src_safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média source hors des racines autorisées"})
                return
            try:
                _push_undo_snapshot(p_res, f"import {src_safe.name}")
                proj = Project(p_res).load()
                entry = proj.import_media(src_safe, reference=bool(body.get("reference", False)))
                self._send_json(HTTPStatus.OK, entry)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/plan":
            intent = str(body.get("intent") or "").strip()
            mem = Memory(self.server.paths)
            try:
                b = mem.budget_status()
            finally:
                mem.close()
            dec = reliability.evaluate_request(intent, budget_eur=b["budget"], remaining_eur=b["reste"])
            plan_res = planner.make_plan(intent, paths=self.server.paths)
            self._send_json(HTTPStatus.OK, {"decision_fiabilite": dec, "plan": plan_res})
            return

        if parsed.path == "/api/actions/qc":
            m_raw = str(body.get("media") or "")
            preset = str(body.get("preset") or "youtube")
            safe = _resolve_safe_media_path(m_raw, self.server.allowed_roots())
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média hors projet autorisé"})
                return
            try:
                brief_arg = {"preset": preset} if preset in qc.PRESETS else None
                rep = qc.run_qc(safe, brief=brief_arg)
                self._send_json(HTTPStatus.OK, rep.to_dict())
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/actions/proxy":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            safe = _resolve_safe_media_path(str(body.get("media") or ""), self.server.allowed_roots())
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média hors projet autorisé"})
                return
            ffmpeg = trusted_which("ffmpeg")
            if not ffmpeg:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": "ffmpeg introuvable"})
                return
            proxy_out = p_res / "bronze" / f"{safe.stem}-proxy.mp4"
            proxy_out.parent.mkdir(parents=True, exist_ok=True)
            rc, err = run([
                ffmpeg, "-y", "-v", "error", "-i", str(safe),
                "-vf", "scale=-2:min(ih\\,540)", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(proxy_out),
            ], timeout=600)
            if rc != 0:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": err[-250:]})
                return
            self._send_json(HTTPStatus.OK, {"proxy": str(proxy_out), "taille_octets": proxy_out.stat().st_size})
            return

        if parsed.path == "/api/actions/clean-audio":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            safe = _resolve_safe_media_path(str(body.get("media") or ""), self.server.allowed_roots())
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média hors projet autorisé"})
                return
            try:
                proj = Project(p_res).load()
                out_clean = workflows.safe_dest(
                    p_res / "gold" / f"{safe.stem}.son-propre.mp4",
                    [proj.media_path(m) for m in proj.data.get("medias", [])],
                    overwrite=True,
                )
                with tempfile.TemporaryDirectory(prefix="vk-st-audio-") as td:
                    tmp_den = Path(td) / "denoised.mp4"
                    den_res = audio.denoise(str(safe), tmp_den)
                    norm_res = audio.normalize(str(tmp_den), out_clean, target=-14.0)
                self._send_json(HTTPStatus.OK, {"sortie": str(out_clean), "debruitage": den_res, "normalisation": norm_res})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/actions/enhance-preview":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            safe = _resolve_safe_media_path(str(body.get("media") or ""), self.server.allowed_roots())
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média hors projet autorisé"})
                return
            try:
                proj = Project(p_res).load()
                prev_out = p_res / "silver" / f"{safe.stem}.apercu-3s.mp4"
                prov = enhance.restore(
                    str(safe), str(prev_out), preview_seconds=float(body.get("extrait_s") or 3.0),
                    overwrite=True, protected=[proj.media_path(m) for m in proj.data.get("medias", [])],
                )
                self._send_json(HTTPStatus.OK, prov)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/actions/silences":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            safe = _resolve_safe_media_path(str(body.get("media") or ""), self.server.allowed_roots())
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média hors projet autorisé"})
                return
            try:
                _push_undo_snapshot(p_res, f"coupe silences {safe.name}")
                info = timeline.media_info(str(safe))
                sils = editing.detect_silences(str(safe))
                keeps = editing.keeps_from_silences(sils, info["duration"])
                tl = editing.timeline_from_keeps(str(safe), keeps, f"{safe.stem}.sans-silences", info=info, reason="studio_silences")
                out_json = p_res / "silver" / f"{safe.stem}.sans-silences.timeline.json"
                out_json.parent.mkdir(parents=True, exist_ok=True)
                out_json.write_text(json.dumps(tl.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self._send_json(HTTPStatus.OK, {"silences_detectes": len(sils), "timeline": str(out_json), "plans": len(tl.clips)})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/actions/beatsync":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            safe_mus = _resolve_safe_media_path(str(body.get("music") or ""), self.server.allowed_roots())
            if not safe_mus:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "musique hors projet autorisé"})
                return
            clips_raw = body.get("clips") or []
            clip_specs: List[Dict[str, Any]] = []
            for cr in clips_raw:
                sc = _resolve_safe_media_path(str(cr), self.server.allowed_roots())
                if not sc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"erreur": f"clip hors projet : {cr}"})
                    return
                cinfo = timeline.media_info(str(sc))
                clip_specs.append({"media": str(sc), "duration_s": cinfo.get("duration") or 5.0, "nom": sc.name})
            if not clip_specs:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": "au moins un clip requis"})
                return
            try:
                _push_undo_snapshot(p_res, "beatsync montage")
                ana = beatsync.analyze_music(str(safe_mus))
                plan = beatsync.plan_musical_montage(ana, clip_specs, style=str(body.get("style") or "energique"))
                base = p_res / "silver" / f"{safe_mus.stem}.beatsync"
                files = workflows.export_all(plan["timeline"], base, include_mlt=True)
                self._send_json(HTTPStatus.OK, {"bpm": ana.get("bpm"), "plans": plan["plans"], "fichiers": files})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/version":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            safe_r = _resolve_safe_media_path(str(body.get("render_path") or ""), [p_res])
            if not safe_r:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "rendu hors projet autorisé"})
                return
            try:
                _push_undo_snapshot(p_res, f"version {body.get('label') or ''}".strip())
                res = workspace.register_version(
                    p_res, safe_r, label=body.get("label"), qc_report=body.get("qc_report"),
                    notes=str(body.get("notes") or ""),
                )
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/comment":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            try:
                _push_undo_snapshot(p_res, "ajout commentaire")
                proj = Project(p_res).load()
                ec = proj.data.get("espace_client") or {}
                versions = ec.get("versions") or []
                ver = str(body.get("version") or (versions[-1]["version"] if versions else "v001"))
                if not versions:
                    ec = workspace._ensure_client_block(proj)
                    ec["versions"].append({
                        "version": "v000", "fichier": str(p_res / "project.json"),
                        "sha256": "", "taille_octets": 0, "cree_le": "",
                        "qc_statut": "NOT_TESTED", "notes": "prévisualisation studio",
                    })
                    proj.save()
                    ver = "v000"
                com = workspace.add_comment(
                    p_res,
                    version=ver,
                    author=str(body.get("auteur") or "Imran"),
                    text=str(body.get("texte") or ""),
                    timestamp_s=body.get("timestamp_s"),
                    scene=body.get("scene"),
                    frame=body.get("image"),
                )
                self._send_json(HTTPStatus.OK, com)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/resolve":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            try:
                _push_undo_snapshot(p_res, f"resolution {body.get('comment_id')}")
                res = workspace.resolve_comment(
                    p_res, str(body.get("comment_id") or ""),
                    str(body.get("validateur") or "Imran"),
                    resolution_note=str(body.get("note") or ""),
                )
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/rights":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            try:
                _push_undo_snapshot(p_res, f"droits {body.get('media_id')}")
                res = workspace.set_asset_rights(
                    p_res, str(body.get("media_id") or ""),
                    str(body.get("licence") or ""),
                    autorise_commercial=bool(body.get("commercial", True)),
                    source=str(body.get("source") or "client"),
                )
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/approve":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            try:
                _push_undo_snapshot(p_res, f"approbation {body.get('version')}")
                res = workspace.approve_version(
                    p_res, str(body.get("version") or ""),
                    str(body.get("validateur") or "Imran"),
                    commercial_delivery=bool(body.get("commercial", True)),
                )
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/deliver":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            try:
                res = workspace.create_delivery_bundle(p_res, str(body.get("version") or ""))
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/undo":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            try:
                self._send_json(HTTPStatus.OK, undo_project_action(p_res))
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/redo":
            p_res = self._require_project(str(body.get("project") or ""))
            if not p_res:
                return
            try:
                self._send_json(HTTPStatus.OK, redo_project_action(p_res))
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"erreur": "route POST inconnue"})


def start_studio(
    port: int = 0,
    open_browser: bool = True,
    paths: Optional[Paths] = None,
    extra_roots: Tuple[Path, ...] = (),
) -> Tuple[StudioServer, str]:
    """Démarre le serveur Studio sur 127.0.0.1 avec un jeton CSRF aléatoire."""
    token = secrets.token_urlsafe(32)
    srv = StudioServer("127.0.0.1", int(port), token, paths=paths, extra_roots=extra_roots)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    return srv, url
