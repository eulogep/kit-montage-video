"""Studio interactif local P8 (`video-kit studio`) — serveur loopback 127.0.0.1 sécurisé.

Architecture (§25) :
  - `dashboard.py` reste 100 % statique sans JS ; `studio.py` fournit une interface web locale
    autonome (zéro CDN) branchée directement sur le noyau Python (`planner`, `reliability`,
    `editing`, `audio`, `qc`, `workspace`, `memory`, `jobs`).
  - Sécurité : liaison stricte `127.0.0.1`, jeton CSRF aléatoire `X-Video-Kit-Token` par session,
    contrôle d'en-tête `Host` / `Origin`, lecture vidéo `Range` restreinte aux médias dans le
    périmètre des projets enregistrés (anti path-traversal et liens symboliques).
"""
from __future__ import annotations

import hmac
import html
import json
import mimetypes
import re
import secrets
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from . import __version__, dashboard, editing, jobs, planner, qc, reliability, timeline, workspace
from .core import Paths
from .memory import Memory
from .project import Project


def _resolve_safe_media_path(raw_path: str, allowed_roots: List[Path]) -> Optional[Path]:
    """Vérifie qu'un média demandé appartient strictement à un dossier projet autorisé."""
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


def _render_studio_html(token: str) -> str:
    tok = html.escape(token, quote=True)
    ver = html.escape(__version__)
    return f"""<!doctype html>
<html lang="fr" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="vk-token" content="{tok}">
<title>Video Agent OS Studio ({ver})</title>
<style>
  :root {{
    --bg: #0f172a; --surface: #1e293b; --border: #334155;
    --fg: #f8fafc; --muted: #cbd5e1; --accent: #38bdf8;
    --ok: #4ade80; --warn: #fbbf24; --err: #f87171;
  }}
  [data-theme="light"] {{
    --bg: #f8fafc; --surface: #ffffff; --border: #cbd5e1;
    --fg: #0f172a; --muted: #334155; --accent: #0369a1;
    --ok: #15803d; --warn: #b45309; --err: #b91c1c;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--fg); line-height: 1.45; }}
  @media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
  header {{ display: flex; justify-content: space-between; align-items: center; padding: 12px 20px; border-bottom: 1px solid var(--border); background: var(--surface); gap: 12px; flex-wrap: wrap; }}
  h1 {{ font-size: 1.05rem; margin: 0; }}
  .badge {{ font-size: .78rem; padding: 3px 8px; border-radius: 999px; border: 1px solid var(--border); color: var(--muted); }}
  main {{ display: grid; grid-template-columns: 300px 1fr 340px; gap: 14px; padding: 14px; max-width: 1480px; margin: 0 auto; }}
  @media (max-width: 1024px) {{ main {{ grid-template-columns: 1fr; }} }}
  section.card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }}
  h2 {{ font-size: .95rem; margin: 0 0 10px 0; }}
  label {{ display: block; font-size: .82rem; color: var(--muted); margin-top: 8px; }}
  input, select, textarea, button {{ font: inherit; color: var(--fg); background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; }}
  input, select, textarea {{ width: 100%; }}
  button {{ cursor: pointer; background: var(--surface); font-weight: 600; }}
  button.primary {{ background: var(--accent); color: #0b1120; border-color: transparent; }}
  [data-theme="light"] button.primary {{ color: #ffffff; }}
  button:focus-visible, input:focus-visible, select:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
  .row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }}
  .list-item {{ padding: 8px; border: 1px solid var(--border); border-radius: 6px; margin-top: 6px; font-size: .85rem; }}
  .list-item button {{ padding: 4px 8px; font-size: .78rem; margin-top: 4px; }}
  video {{ width: 100%; max-height: 360px; background: #000; border-radius: 8px; }}
  pre.log {{ background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 10px; font-size: .8rem; overflow: auto; max-height: 230px; white-space: pre-wrap; }}
  .ok {{ color: var(--ok); }} .warn {{ color: var(--warn); }} .err {{ color: var(--err); }}
  .kbd {{ font-family: monospace; font-size: .75rem; padding: 1px 5px; border: 1px solid var(--border); border-radius: 4px; }}
</style>
</head>
<body>
<header>
  <div>
    <h1>Video Agent OS Studio <span class="badge">v{ver} — Local-first · Budget 0 € par défaut</span></h1>
  </div>
  <div class="row" style="margin-top:0">
    <span class="badge">Raccourcis : <span class="kbd">Espace</span>/<span class="kbd">J</span>/<span class="kbd">K</span>/<span class="kbd">L</span> vidéo · <span class="kbd">M</span> son · <span class="kbd">/</span> demande</span>
    <button type="button" id="themeBtn">Thème clair/sombre</button>
  </div>
</header>
<main>
  <section class="card" aria-label="Projets et médias">
    <h2>1. Projets &amp; Médias</h2>
    <div class="row">
      <button type="button" id="refreshBtn">Actualiser</button>
    </div>
    <div id="projectsList" aria-live="polite"><p class="badge">Chargement…</p></div>
    <label for="projectSelect">Projet actif</label>
    <select id="projectSelect"></select>
    <div id="mediaList"></div>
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
      <button type="button" id="qcBtn" title="Vérifier lisibilité, durée, sonie et format">Contrôle qualité</button>
    </div>
    <details style="margin-top:8px">
      <summary style="cursor:pointer;font-size:.85rem;color:var(--muted)">Paramètres avancés (seuil silence, preset QC)</summary>
      <label for="presetSelect">Preset de livraison</label>
      <select id="presetSelect"><option value="youtube">YouTube (16:9)</option><option value="shorts">Shorts (9:16)</option><option value="tiktok">TikTok (9:16)</option></select>
    </details>
    <div style="margin-top:10px">
      <video id="player" controls preload="metadata"></video>
    </div>
    <h2>Résultat / Décision EAES</h2>
    <pre id="outputLog" class="log" aria-live="polite">Prêt. Sélectionnez un projet ou formulez une demande.</pre>
  </section>

  <section class="card" aria-label="Retours client et budget">
    <h2>3. Retours horodatés &amp; Budget</h2>
    <div id="budgetBox" class="list-item">Budget : chargement…</div>
    <label for="commentText">Ajouter une note au timecode actuel du lecteur</label>
    <input id="commentText" type="text" placeholder="Ex : baisser la musique ici">
    <div class="row">
      <input id="commentAuthor" type="text" value="Imran" aria-label="Auteur" style="max-width:120px">
      <button type="button" id="addCommentBtn">Noter au timecode</button>
    </div>
    <div id="commentsList"></div>
  </section>
</main>
<script>
(() => {{
  const TOKEN = document.querySelector('meta[name="vk-token"]').content;
  const out = document.getElementById('outputLog');
  const player = document.getElementById('player');
  const projSel = document.getElementById('projectSelect');
  const mediaList = document.getElementById('mediaList');
  const projectsList = document.getElementById('projectsList');
  const commentsList = document.getElementById('commentsList');
  const budgetBox = document.getElementById('budgetBox');
  let state = {{ projects: [], currentMedia: null }};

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

  function show(obj) {{
    out.textContent = typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2);
  }}

  async function loadWorkspace() {{
    const projDir = projSel.value;
    commentsList.innerHTML = '';
    if (!projDir) return;
    try {{
      const ws = await api('/api/workspace?project=' + encodeURIComponent(projDir));
      const pdata = ws.projet_detail || {{}};
      mediaList.innerHTML = '';
      (pdata.medias || []).forEach(m => {{
        const div = document.createElement('div');
        div.className = 'list-item';
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.textContent = 'Prévisualiser ' + (m.id || m.nom || m.chemin);
        btn.onclick = () => {{
          state.currentMedia = m.chemin_absolu || m.chemin;
          player.src = '/api/media?project=' + encodeURIComponent(projDir) + '&path=' + encodeURIComponent(state.currentMedia);
        }};
        div.textContent = (m.id || '') + ' — ' + (m.nom || m.chemin || '') + ' ';
        div.appendChild(btn);
        mediaList.appendChild(div);
      }});
      const coms = (pdata.espace_client && pdata.espace_client.commentaires) || [];
      coms.forEach(c => {{
        const div = document.createElement('div');
        div.className = 'list-item';
        const tc = c.timestamp_s != null ? ('@ ' + c.timestamp_s.toFixed(1) + 's ') : '';
        div.textContent = `[${{c.statut}}] ${{tc}}${{c.auteur}}: ${{c.texte}}`;
        commentsList.appendChild(div);
      }});
    }} catch (e) {{ show('Erreur espace client : ' + e.message); }}
  }}

  async function refreshAll() {{
    try {{
      const s = await api('/api/state');
      state.projects = s.projets || [];
      const b = s.budget || {{}};
      budgetBox.textContent = `Budget : ${{(b.depense || 0).toFixed(2)}} / ${{(b.budget || 0).toFixed(2)}} € (restant ${{(b.reste || 0).toFixed(2)}} €)`;
      projectsList.innerHTML = state.projects.length ? '' : '<p class="badge">Aucun projet enregistré dans le tableau local.</p>';
      projSel.innerHTML = '';
      state.projects.forEach(p => {{
        const opt = document.createElement('option');
        opt.value = p.dossier; opt.textContent = p.nom + ' (' + p.medias + ' médias)';
        projSel.appendChild(opt);
      }});
      await loadWorkspace();
    }} catch (e) {{ show('Erreur : ' + e.message); }}
  }}

  document.getElementById('refreshBtn').onclick = refreshAll;
  projSel.onchange = loadWorkspace;
  document.getElementById('themeBtn').onclick = () => {{
    const cur = document.documentElement.getAttribute('data-theme');
    document.documentElement.setAttribute('data-theme', cur === 'dark' ? 'light' : 'dark');
  }};

  document.getElementById('planBtn').onclick = async () => {{
    const intent = document.getElementById('intentInput').value.trim();
    if (!intent) return show('Saisissez une demande.');
    try {{ show(await api('/api/plan', {{ intent }})); }} catch (e) {{ show('Erreur : ' + e.message); }}
  }};

  document.getElementById('silencesBtn').onclick = async () => {{
    if (!projSel.value || !state.currentMedia) return show('Sélectionnez un média dans un projet.');
    try {{ show(await api('/api/actions/silences', {{ project: projSel.value, media: state.currentMedia }})); }} catch (e) {{ show('Erreur : ' + e.message); }}
  }};

  document.getElementById('qcBtn').onclick = async () => {{
    if (!state.currentMedia) return show('Sélectionnez un média.');
    try {{ show(await api('/api/actions/qc', {{ media: state.currentMedia, preset: document.getElementById('presetSelect').value }})); }} catch (e) {{ show('Erreur : ' + e.message); }}
  }};

  document.getElementById('addCommentBtn').onclick = async () => {{
    const txt = document.getElementById('commentText').value.trim();
    if (!projSel.value || !txt) return show('Sélectionnez un projet et écrivez un retour.');
    try {{
      const res = await api('/api/workspace/comment', {{
        project: projSel.value,
        auteur: document.getElementById('commentAuthor').value || 'Imran',
        texte: txt,
        timestamp_s: player.currentTime || 0
      }});
      show(res);
      document.getElementById('commentText').value = '';
      await loadWorkspace();
    }} catch (e) {{ show('Erreur : ' + e.message); }}
  }};

  document.addEventListener('keydown', e => {{
    if (e.key === '/' && document.activeElement.tagName !== 'INPUT') {{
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
        self.extra_roots = tuple(Path(r) for r in extra_roots)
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
            p_raw = (qs.get("project") or [""])[0]
            allowed = self.server.registered_project_roots()
            p_resolved = None
            try:
                cand = Path(p_raw).resolve(strict=True)
                if any(cand == r.resolve(strict=True) for r in allowed if r.exists()):
                    p_resolved = cand
            except OSError:
                p_resolved = None
            if not p_resolved or not (p_resolved / "project.json").exists():
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "projet hors périmètre autorisé"})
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
            allowed = self.server.registered_project_roots()
            safe = _resolve_safe_media_path(p_raw, allowed)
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
            safe = _resolve_safe_media_path(m_raw, self.server.registered_project_roots())
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média hors projet autorisé"})
                return
            try:
                rep = qc.run_qc(safe, brief=preset)
                self._send_json(HTTPStatus.OK, rep)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/actions/silences":
            proj_raw = str(body.get("project") or "")
            m_raw = str(body.get("media") or "")
            allowed = self.server.registered_project_roots()
            safe = _resolve_safe_media_path(m_raw, allowed)
            if not safe:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "média hors projet autorisé"})
                return
            try:
                proj = Project(Path(proj_raw)).load()
                info = timeline.media_info(str(safe))
                sils = editing.detect_silences(str(safe))
                keeps = editing.keeps_from_silences(sils, info["duration"])
                tl = editing.timeline_from_keeps(str(safe), keeps, f"{safe.stem}.sans-silences", info=info, reason="studio_silences")
                out_json = proj.root / "silver" / f"{safe.stem}.sans-silences.timeline.json"
                out_json.parent.mkdir(parents=True, exist_ok=True)
                out_json.write_text(json.dumps(tl.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self._send_json(HTTPStatus.OK, {"silences_detectes": len(sils), "timeline": str(out_json), "plans": len(tl.clips)})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"erreur": str(exc)})
            return

        if parsed.path == "/api/workspace/comment":
            proj_raw = str(body.get("project") or "")
            allowed = [r.resolve() for r in self.server.registered_project_roots() if r.exists()]
            try:
                p_res = Path(proj_raw).resolve(strict=True)
            except OSError:
                p_res = None
            if not p_res or p_res not in allowed:
                self._send_json(HTTPStatus.FORBIDDEN, {"erreur": "projet hors périmètre autorisé"})
                return
            try:
                proj = Project(p_res).load()
                ec = proj.data.get("espace_client") or {}
                versions = ec.get("versions") or []
                ver = str(body.get("version") or (versions[-1]["version"] if versions else "v001"))
                if not versions:
                    # Aucun rendu versionné : enregistrer un retour général sur maquette v000
                    ec = workspace._ensure_client_block(proj)
                    ec["versions"].append({"version": "v000", "fichier": str(p_res / "project.json"), "sha256": "", "taille_octets": 0, "cree_le": "", "qc_statut": "NOT_TESTED", "notes": "prévisualisation studio"})
                    proj.save()
                    ver = "v000"
                com = workspace.add_comment(
                    p_res,
                    version=ver,
                    author=str(body.get("auteur") or "Imran"),
                    text=str(body.get("texte") or ""),
                    timestamp_s=body.get("timestamp_s"),
                )
                self._send_json(HTTPStatus.OK, com)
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
