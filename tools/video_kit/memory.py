"""Mémoire locale du kit (SQLite) : préférences, recettes, corrections, erreurs et solutions, plans, dépenses.

Principes :
- chaque entrée porte sa provenance (source, date, projet, validée ou non par l'utilisateur) ;
- aucun média n'est stocké : du texte seulement (taille limitée, octets nuls refusés) ;
- tout est consultable, exportable et oubliable ; `reinitialiser` déplace la base au lieu de l'effacer ;
- aucune donnée ne quitte la machine.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import Paths, load_json, now_iso

KINDS = ("preference", "recette", "style", "correction", "solution", "rendu", "projet", "note")
MAX_TEXT = 64 * 1024
LOOP_THRESHOLD = 2  # même erreur vue 2 fois : arrêter et analyser au lieu de réessayer

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memoires (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  type TEXT NOT NULL,
  sujet TEXT NOT NULL,
  contenu TEXT NOT NULL,
  projet TEXT,
  source TEXT NOT NULL,
  valide INTEGER NOT NULL DEFAULT 0,
  cree TEXT NOT NULL,
  maj TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS erreurs (
  signature TEXT PRIMARY KEY,
  commande TEXT NOT NULL,
  message TEXT NOT NULL,
  occurrences INTEGER NOT NULL,
  premiere TEXT NOT NULL,
  derniere TEXT NOT NULL,
  solution_id INTEGER REFERENCES memoires(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS plans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cree TEXT NOT NULL,
  intention TEXT NOT NULL,
  plan TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS depenses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cree TEXT NOT NULL,
  fournisseur TEXT NOT NULL,
  montant REAL NOT NULL,
  devise TEXT NOT NULL,
  projet TEXT,
  detail TEXT,
  source TEXT NOT NULL,
  montant_estime REAL,
  reconcilie_le TEXT
);
"""


class MemoryError_(ValueError):
    pass


def _check_text(label: str, value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MemoryError_(f"{label} vide")
    if "\x00" in value:
        raise MemoryError_(f"{label} : contenu binaire refusé (la mémoire ne stocke aucun média)")
    if len(value.encode("utf-8")) > MAX_TEXT:
        raise MemoryError_(f"{label} : plus de {MAX_TEXT // 1024} Kio (la mémoire ne stocke que du texte court ; "
                           "noter un chemin et une empreinte plutôt qu'un contenu)")
    return value.strip()


class Memory:
    def __init__(self, paths: Optional[Paths] = None):
        self.paths = paths or Paths()
        self.file = self.paths.state_dir / "memory.db"
        self.config_file = self.paths.state_dir / "config.json"
        self.paths.state_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.file))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(depenses)").fetchall()}
        if "montant_estime" not in cols:
            self.db.execute("ALTER TABLE depenses ADD COLUMN montant_estime REAL")
        if "reconcilie_le" not in cols:
            self.db.execute("ALTER TABLE depenses ADD COLUMN reconcilie_le TEXT")
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('schema', '1')")
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "Memory":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ mémoires
    def add(self, kind: str, sujet: str, contenu: str, source: str, projet: Optional[str] = None,
            valide: bool = False) -> int:
        if kind not in KINDS:
            raise MemoryError_(f"type inconnu : {kind} (types : {', '.join(KINDS)})")
        sujet, contenu, source = _check_text("sujet", sujet), _check_text("contenu", contenu), _check_text("source", source)
        t = now_iso()
        cur = self.db.execute(
            "INSERT INTO memoires (type, sujet, contenu, projet, source, valide, cree, maj) VALUES (?,?,?,?,?,?,?,?)",
            (kind, sujet, contenu, projet, source, int(valide), t, t))
        self.db.commit()
        return int(cur.lastrowid)

    def validate(self, mid: int) -> bool:
        cur = self.db.execute("UPDATE memoires SET valide = 1, maj = ? WHERE id = ?", (now_iso(), mid))
        self.db.commit()
        return cur.rowcount == 1

    def list(self, kind: Optional[str] = None, projet: Optional[str] = None, query: Optional[str] = None,
             valide_only: bool = False) -> List[Dict[str, Any]]:
        sql, args = "SELECT * FROM memoires WHERE 1=1", []
        if kind:
            sql += " AND type = ?"
            args.append(kind)
        if projet:
            sql += " AND projet = ?"
            args.append(projet)
        if valide_only:
            sql += " AND valide = 1"
        if query:
            for word in query.split():
                sql += " AND (sujet LIKE ? OR contenu LIKE ?)"
                args += [f"%{word}%", f"%{word}%"]
        sql += " ORDER BY valide DESC, maj DESC"
        return [dict(r) for r in self.db.execute(sql, args)]

    def forget(self, mid: int) -> bool:
        """Oubli réel (demande explicite de l'utilisateur) : la ligne est effacée, puis la base compactée."""
        cur = self.db.execute("DELETE FROM memoires WHERE id = ?", (mid,))
        self.db.commit()
        if cur.rowcount:
            self.db.execute("VACUUM")
        return cur.rowcount == 1

    # ------------------------------------------------------------------ erreurs et boucles
    @staticmethod
    def signature(command: str, message: str) -> str:
        """Même erreur = même commande (sans chemins ni nombres) + même première ligne d'erreur normalisée."""
        def norm(s: str) -> str:
            s = s.strip().splitlines()[0] if s.strip() else ""
            s = re.sub(r"(/|[A-Za-z]:\\)[^\s'\"]+", "<chemin>", s)
            s = re.sub(r"\d+(\.\d+)?", "<n>", s)
            return re.sub(r"\s+", " ", s).lower()
        cmd = " ".join(w for w in command.split() if not w.startswith(("/", "~", ".")))
        return hashlib.sha256((norm(cmd) + "|" + norm(message)).encode()).hexdigest()[:12]

    def record_error(self, command: str, message: str) -> Dict[str, Any]:
        command, message = _check_text("commande", command), _check_text("message", message)
        sig = self.signature(command, message)
        t = now_iso()
        row = self.db.execute("SELECT * FROM erreurs WHERE signature = ?", (sig,)).fetchone()
        if row:
            self.db.execute("UPDATE erreurs SET occurrences = occurrences + 1, derniere = ? WHERE signature = ?", (t, sig))
        else:
            self.db.execute("INSERT INTO erreurs VALUES (?,?,?,?,?,?,NULL)", (sig, command, message[:2000], 1, t, t))
        self.db.commit()
        row = dict(self.db.execute("SELECT * FROM erreurs WHERE signature = ?", (sig,)).fetchone())
        sol = None
        if row["solution_id"]:
            r = self.db.execute("SELECT * FROM memoires WHERE id = ?", (row["solution_id"],)).fetchone()
            sol = dict(r) if r else None
        row["solution"] = sol
        row["boucle"] = row["occurrences"] >= LOOP_THRESHOLD
        return row

    def attach_solution(self, signature: str, contenu: str, source: str, valide: bool = False) -> int:
        row = self.db.execute("SELECT * FROM erreurs WHERE signature = ?", (signature,)).fetchone()
        if not row:
            raise MemoryError_(f"erreur inconnue : {signature}")
        mid = self.add("solution", f"erreur {signature} : {row['commande'][:80]}", contenu, source, valide=valide)
        self.db.execute("UPDATE erreurs SET solution_id = ?, occurrences = 0 WHERE signature = ?", (mid, signature))
        self.db.commit()
        return mid

    def errors(self) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM erreurs ORDER BY derniere DESC")]

    # ------------------------------------------------------------------ plans
    def log_plan(self, intention: str, plan: Dict[str, Any]) -> int:
        cur = self.db.execute("INSERT INTO plans (cree, intention, plan) VALUES (?,?,?)",
                              (now_iso(), intention[:2000], json.dumps(plan, ensure_ascii=False)))
        self.db.commit()
        return int(cur.lastrowid)

    def plans(self, limit: int = 20) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM plans ORDER BY id DESC LIMIT ?", (limit,))]

    # ------------------------------------------------------------------ budget et dépenses
    def config(self) -> Dict[str, Any]:
        cfg: Dict[str, Any] = {"budget_mensuel": 0.0, "devise": "EUR", "seuil_alerte_pct": 80.0,
                               "budgets_projets": {}}
        if self.config_file.exists():
            cfg.update(load_json(self.config_file))
        return cfg

    def _save_config(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        tmp = self.config_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.config_file)
        return cfg

    def set_budget(self, montant: float, devise: Optional[str] = None) -> Dict[str, Any]:
        if montant < 0:
            raise MemoryError_("budget négatif")
        cfg = self.config()
        dev = (devise or cfg.get("devise") or "EUR").upper()
        cfg.update({"budget_mensuel": float(montant), "devise": dev, "budget_defini_le": now_iso()})
        return self._save_config(cfg)

    def set_alert_threshold(self, pct: float) -> Dict[str, Any]:
        if not 0 < float(pct) <= 100:
            raise MemoryError_("seuil d'alerte hors de ]0, 100]")
        cfg = self.config()
        cfg["seuil_alerte_pct"] = round(float(pct), 1)
        return self._save_config(cfg)

    def set_project_budget(self, projet: str, montant: float) -> Dict[str, Any]:
        projet = _check_text("projet", projet)
        if montant < 0:
            raise MemoryError_("budget de projet négatif")
        cfg = self.config()
        pb = dict(cfg.get("budgets_projets") or {})
        pb[projet] = float(montant)
        cfg["budgets_projets"] = pb
        return self._save_config(cfg)

    def add_expense(self, fournisseur: str, montant: float, devise: str, source: str,
                    projet: Optional[str] = None, detail: Optional[str] = None) -> int:
        if montant < 0:
            raise MemoryError_("montant négatif")
        cur = self.db.execute(
            "INSERT INTO depenses (cree, fournisseur, montant, devise, projet, detail, source) VALUES (?,?,?,?,?,?,?)",
            (now_iso(), _check_text("fournisseur", fournisseur), float(montant), devise.upper(), projet, detail,
             _check_text("source", source)))
        self.db.commit()
        return int(cur.lastrowid)

    def list_expenses(self, month: Optional[str] = None, fournisseur: Optional[str] = None,
                      projet: Optional[str] = None) -> List[Dict[str, Any]]:
        sql, args = "SELECT * FROM depenses WHERE 1=1", []
        if month:
            sql += " AND substr(cree,1,7) = ?"
            args.append(month)
        if fournisseur:
            sql += " AND lower(fournisseur) = lower(?)"
            args.append(fournisseur)
        if projet:
            sql += " AND projet = ?"
            args.append(projet)
        sql += " ORDER BY id DESC"
        return [dict(r) for r in self.db.execute(sql, args)]

    def reconcile_expense(self, expense_id: int, actual_amount: float, source: str,
                          note: Optional[str] = None) -> Dict[str, Any]:
        """Remplace une estimation par le montant réellement facturé, en conservant l'estimation initiale."""
        if actual_amount < 0:
            raise MemoryError_("montant négatif")
        source = _check_text("source", source)
        row = self.db.execute("SELECT * FROM depenses WHERE id = ?", (expense_id,)).fetchone()
        if not row:
            raise MemoryError_(f"dépense inconnue : {expense_id}")
        est = row["montant_estime"] if row["montant_estime"] is not None else row["montant"]
        detail = row["detail"] or ""
        if note:
            detail = (detail + " | " + _check_text("note", note)).strip(" |")
        t = now_iso()
        self.db.execute(
            "UPDATE depenses SET montant = ?, montant_estime = ?, source = ?, detail = ?, reconcilie_le = ? WHERE id = ?",
            (float(actual_amount), float(est), source, detail, t, expense_id))
        self.db.commit()
        return dict(self.db.execute("SELECT * FROM depenses WHERE id = ?", (expense_id,)).fetchone())

    def project_budget_status(self, projet: str) -> Dict[str, Any]:
        cfg = self.config()
        dev = cfg["devise"]
        cap = (cfg.get("budgets_projets") or {}).get(projet)
        rows = self.db.execute(
            "SELECT devise, SUM(montant) AS total FROM depenses WHERE projet = ? GROUP BY devise", (projet,)
        ).fetchall()
        spent = {r["devise"]: round(r["total"], 2) for r in rows}
        main_spent = spent.get(dev, 0.0)
        other = {d: v for d, v in spent.items() if d != dev}
        remaining = round(float(cap) - main_spent, 2) if cap is not None else None
        pct = round(100.0 * main_spent / float(cap), 1) if cap and cap > 0 else None
        thr = float(cfg.get("seuil_alerte_pct", 80.0))
        return {
            "projet": projet,
            "devise": dev,
            "plafond": float(cap) if cap is not None else None,
            "depense": main_spent,
            "reste": remaining,
            "autres_devises": other,
            "pourcentage_utilise": pct,
            "alerte_seuil": bool(pct is not None and pct >= thr),
            "depasse": bool(cap is not None and remaining is not None and remaining <= 0),
        }

    def budget_status(self, today: Optional[_dt.date] = None) -> Dict[str, Any]:
        cfg = self.config()
        today = today or _dt.datetime.now(_dt.timezone.utc).date()
        month = today.strftime("%Y-%m")
        rows = self.db.execute("SELECT devise, SUM(montant) AS total FROM depenses WHERE substr(cree,1,7) = ? GROUP BY devise",
                               (month,)).fetchall()
        spent = {r["devise"]: round(r["total"], 2) for r in rows}
        dev = cfg["devise"]
        other = {d: v for d, v in spent.items() if d != dev}
        budget = float(cfg["budget_mensuel"])
        main_spent = spent.get(dev, 0.0)
        remaining = round(budget - main_spent, 2)
        thr = float(cfg.get("seuil_alerte_pct", 80.0))
        pct = round(100.0 * main_spent / budget, 1) if budget > 0 else None
        by_prov: Dict[str, Dict[str, float]] = {}
        for r in self.db.execute(
            "SELECT fournisseur, devise, SUM(montant) AS total FROM depenses WHERE substr(cree,1,7) = ? "
            "GROUP BY fournisseur, devise", (month,)
        ).fetchall():
            by_prov.setdefault(r["fournisseur"], {})[r["devise"]] = round(r["total"], 2)
        by_proj: Dict[str, Dict[str, float]] = {}
        for r in self.db.execute(
            "SELECT COALESCE(projet, '(hors projet)') AS p, devise, SUM(montant) AS total FROM depenses "
            "WHERE substr(cree,1,7) = ? GROUP BY p, devise", (month,)
        ).fetchall():
            by_proj.setdefault(r["p"], {})[r["devise"]] = round(r["total"], 2)
        unrec = self.db.execute(
            "SELECT COUNT(*) FROM depenses WHERE substr(cree,1,7) = ? AND reconcilie_le IS NULL "
            "AND (lower(COALESCE(detail,'')) LIKE '%estimation%' OR lower(source) LIKE '%estimation%')",
            (month,)
        ).fetchone()[0]
        return {"mois": month, "budget": budget, "devise": dev, "depense": main_spent,
                "reste": remaining, "autres_devises": other,
                "payant_autorise": budget > 0 and remaining > 0,
                "pourcentage_utilise": pct, "seuil_alerte_pct": thr,
                "alerte_seuil": bool(pct is not None and pct >= thr),
                "depasse": bool(budget > 0 and remaining <= 0),
                "par_fournisseur": by_prov, "par_projet": by_proj,
                "estimations_non_reconciliees": int(unrec)}

    # ------------------------------------------------------------------ export / import / réinitialisation
    def export(self) -> Dict[str, Any]:
        return {"format": "video-kit-memoire", "schema": 1, "exporte_le": now_iso(),
                "memoires": self.list(), "erreurs": self.errors(),
                "depenses": [dict(r) for r in self.db.execute("SELECT * FROM depenses ORDER BY id")],
                "config": self.config()}

    def import_(self, data: Dict[str, Any], source_label: str) -> int:
        if data.get("format") != "video-kit-memoire":
            raise MemoryError_("fichier non reconnu (format video-kit-memoire attendu)")
        n = 0
        for m in data.get("memoires", []):
            # La provenance d'origine est gardée, et l'import est noté.
            self.add(m["type"], m["sujet"], m["contenu"], f"{m['source']} (importé de {source_label})",
                     m.get("projet"), bool(m.get("valide")))
            n += 1
        return n

    def reset(self) -> Path:
        """Déplace la base (et la config) dans les sauvegardes : rien n'est effacé."""
        self.close()
        dest = self.paths.backups / ("memoire-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
        dest.mkdir(parents=True, exist_ok=True)
        shutil.move(str(self.file), str(dest / self.file.name))
        if self.config_file.exists():
            shutil.move(str(self.config_file), str(dest / self.config_file.name))
        return dest
