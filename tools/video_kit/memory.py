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
  source TEXT NOT NULL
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
        cfg = {"budget_mensuel": 0.0, "devise": "EUR"}
        if self.config_file.exists():
            cfg.update(load_json(self.config_file))
        return cfg

    def set_budget(self, montant: float, devise: str = "EUR") -> Dict[str, Any]:
        if montant < 0:
            raise MemoryError_("budget négatif")
        cfg = self.config()
        cfg.update({"budget_mensuel": float(montant), "devise": devise.upper(), "budget_defini_le": now_iso()})
        tmp = self.config_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.config_file)
        return cfg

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
        remaining = round(budget - spent.get(dev, 0.0), 2)
        return {"mois": month, "budget": budget, "devise": dev, "depense": spent.get(dev, 0.0),
                "reste": remaining, "autres_devises": other,
                "payant_autorise": budget > 0 and remaining > 0}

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
