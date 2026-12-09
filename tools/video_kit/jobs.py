"""Contrats de tâches persistants, idempotents, résumables et réservations budgétaires atomiques (§32)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from .core import Paths, now_iso, sha256_file
from .memory import Memory

JOB_STATUSES = (
    "PLANNED",
    "WAITING_APPROVAL",
    "QUEUED",
    "RUNNING",
    "PAUSED",
    "FAILED",
    "CANCELLED",
    "COMPLETED",
    "QUALITY_REJECTED",
    "VALIDATED",
)

MAX_AUTO_RETRIES = 3

JOBS_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY,
  project_id TEXT,
  intent TEXT NOT NULL,
  capability TEXT NOT NULL,
  provider TEXT NOT NULL,
  input_references TEXT NOT NULL,
  input_hashes TEXT NOT NULL,
  parameters TEXT NOT NULL,
  dependencies TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  permission_decision TEXT NOT NULL,
  budget_estime REAL NOT NULL DEFAULT 0.0,
  budget_reserve REAL NOT NULL DEFAULT 0.0,
  budget_reel REAL,
  devise TEXT NOT NULL DEFAULT 'EUR',
  status TEXT NOT NULL,
  started_at TEXT,
  completed_at TEXT,
  outputs TEXT NOT NULL,
  output_hashes TEXT NOT NULL,
  quality_results TEXT,
  error TEXT,
  retry_count INTEGER NOT NULL DEFAULT 0,
  provenance TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_idem ON jobs(idempotency_key);
CREATE TABLE IF NOT EXISTS reservations_budget (
  reservation_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
  projet TEXT,
  fournisseur TEXT NOT NULL,
  montant REAL NOT NULL,
  devise TEXT NOT NULL,
  statut TEXT NOT NULL,
  cree_le TEXT NOT NULL,
  mis_a_jour_le TEXT NOT NULL
);
"""


def _init_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(JOBS_SCHEMA)
    conn.commit()


def hash_inputs(paths: Sequence[Path]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for p in paths:
        rp = Path(p).expanduser().resolve()
        out[str(rp)] = sha256_file(rp) if rp.is_file() else "missing"
    return out


def make_idempotency_key(capability: str, provider: str, input_hashes: Dict[str, str],
                         parameters: Dict[str, Any]) -> str:
    payload = {
        "capability": capability,
        "provider": provider,
        "input_hashes": input_hashes,
        "parameters": parameters,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


def _row_to_job(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    for key in ("input_references", "input_hashes", "parameters", "dependencies", "outputs", "output_hashes", "provenance"):
        if isinstance(d.get(key), str):
            d[key] = json.loads(d[key])
    if isinstance(d.get("quality_results"), str):
        d["quality_results"] = json.loads(d["quality_results"])
    return d


class JobStore:
    """Gestionnaire persistant de jobs dans `~/.claude/video-kit/memory.db`."""

    def __init__(self, paths: Optional[Paths] = None):
        self.mem = Memory(paths)
        _init_tables(self.mem.db)

    def close(self) -> None:
        self.mem.close()

    def __enter__(self) -> "JobStore":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def create_job(
        self,
        *,
        intent: str,
        capability: str,
        provider: str,
        project_id: Optional[str] = None,
        input_references: Optional[Sequence[str]] = None,
        parameters: Optional[Dict[str, Any]] = None,
        dependencies: Optional[Sequence[str]] = None,
        permission_decision: str = "EXECUTE",
        budget_estime: float = 0.0,
        devise: str = "EUR",
        provenance: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        refs = [str(Path(r).expanduser()) for r in (input_references or [])]
        ihashes = hash_inputs([Path(r) for r in refs if r])
        params = dict(parameters or {})
        idem = make_idempotency_key(capability, provider, ihashes, params)
        status = "WAITING_APPROVAL" if permission_decision == "ESCALATE" else (
            "CANCELLED" if permission_decision == "DECLINE" else "PLANNED"
        )
        jid = "job-" + uuid.uuid4().hex[:12]
        t = now_iso()
        self.mem.db.execute(
            """INSERT INTO jobs (
              job_id, project_id, intent, capability, provider,
              input_references, input_hashes, parameters, dependencies, idempotency_key,
              permission_decision, budget_estime, budget_reserve, budget_reel, devise,
              status, started_at, completed_at, outputs, output_hashes, quality_results,
              error, retry_count, provenance, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                jid, project_id, intent, capability, provider,
                json.dumps(refs, ensure_ascii=False), json.dumps(ihashes, ensure_ascii=False),
                json.dumps(params, sort_keys=True, ensure_ascii=False),
                json.dumps(list(dependencies or []), ensure_ascii=False),
                idem, permission_decision, float(budget_estime), 0.0, None, devise.upper(),
                status, None, None, "[]", "{}", None, None, 0,
                json.dumps(provenance or {"source": "video-kit"}, ensure_ascii=False), t, t,
            ),
        )
        self.mem.db.commit()
        return self.get_job(jid)  # type: ignore[return-value]

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        row = self.mem.db.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return _row_to_job(row) if row else None

    def list_jobs(self, project_id: Optional[str] = None, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        sql, args = "SELECT * FROM jobs WHERE 1=1", []
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        if status:
            sql += " AND status = ?"
            args.append(status)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        return [_row_to_job(r) for r in self.mem.db.execute(sql, args).fetchall()]

    def find_completed_by_idempotency(self, idempotency_key: str) -> Optional[Dict[str, Any]]:
        rows = self.mem.db.execute(
            "SELECT * FROM jobs WHERE idempotency_key = ? AND status IN ('COMPLETED', 'VALIDATED') ORDER BY updated_at DESC",
            (idempotency_key,),
        ).fetchall()
        for r in rows:
            j = _row_to_job(r)
            outs = j["outputs"]
            ohashes = j["output_hashes"]
            if outs and all(Path(o).is_file() and sha256_file(Path(o)) == ohashes.get(o) for o in outs):
                return j
        return None

    def reserve_budget(self, job_id: str, amount: float, devise: str = "EUR",
                       fournisseur: str = "API", projet: Optional[str] = None) -> Dict[str, Any]:
        """Réservation budgétaire atomique (BEGIN IMMEDIATE) pour éviter les dépassements concurrents."""
        if amount < 0:
            raise ValueError("montant de réservation négatif")
        if amount == 0:
            return {"reserved": 0.0, "reservation_id": None}
        dev = devise.upper()
        rid = "res-" + uuid.uuid4().hex[:10]
        t = now_iso()
        conn = self.mem.db
        conn.execute("BEGIN IMMEDIATE")
        try:
            st = self.mem.budget_status()
            active_sum = conn.execute(
                "SELECT COALESCE(SUM(montant), 0.0) FROM reservations_budget WHERE statut = 'ACTIVE' AND devise = ?",
                (dev,),
            ).fetchone()[0]
            available = float(st["reste"]) - float(active_sum) if st["devise"] == dev else 0.0
            if not st["payant_autorise"] or amount > available + 1e-9:
                conn.rollback()
                raise RuntimeError(
                    f"réservation refusée ({amount:g} {dev}) : disponible réel après réservations actives = {max(0.0, available):g} {dev}"
                )
            if projet:
                ps = self.mem.project_budget_status(projet)
                if ps["plafond"] is not None:
                    proj_res = conn.execute(
                        "SELECT COALESCE(SUM(montant), 0.0) FROM reservations_budget WHERE statut = 'ACTIVE' AND projet = ?",
                        (projet,),
                    ).fetchone()[0]
                    if amount > float(ps["reste"] or 0.0) - float(proj_res) + 1e-9:
                        conn.rollback()
                        raise RuntimeError(f"plafond du projet « {projet} » dépassé par cette réservation")
            conn.execute(
                "INSERT INTO reservations_budget VALUES (?,?,?,?,?,?,?, ?,?)",
                (rid, job_id, projet, fournisseur, float(amount), dev, "ACTIVE", t, t),
            )
            conn.execute("UPDATE jobs SET budget_reserve = ?, updated_at = ? WHERE job_id = ?", (float(amount), t, job_id))
            conn.commit()
            return {"reservation_id": rid, "reserved": float(amount), "devise": dev}
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise

    def release_reservation(self, reservation_id: str, actual_cost: Optional[float] = None, commit_expense: bool = False) -> None:
        t = now_iso()
        row = self.mem.db.execute("SELECT * FROM reservations_budget WHERE reservation_id = ?", (reservation_id,)).fetchone()
        if not row:
            return
        new_status = "COMMITTED" if commit_expense else "RELEASED"
        self.mem.db.execute(
            "UPDATE reservations_budget SET statut = ?, mis_a_jour_le = ? WHERE reservation_id = ?",
            (new_status, t, reservation_id),
        )
        if commit_expense:
            amt = float(row["montant"] if actual_cost is None else actual_cost)
            self.mem.db.execute(
                "UPDATE jobs SET budget_reel = ?, updated_at = ? WHERE job_id = ?",
                (amt, t, row["job_id"]),
            )
            if amt > 0:
                self.mem.add_expense(row["fournisseur"], amt, row["devise"],
                                     source=f"job:{row['job_id']}", projet=row["projet"],
                                     detail=f"exécution job {row['job_id']}")
        self.mem.db.commit()

    def transition(self, job_id: str, status: str, **fields: Any) -> Dict[str, Any]:
        if status not in JOB_STATUSES:
            raise ValueError(f"statut de job invalide : {status}")
        t = now_iso()
        sets = ["status = ?", "updated_at = ?"]
        vals: List[Any] = [status, t]
        for col, v in fields.items():
            if col in ("outputs", "output_hashes", "quality_results", "provenance") and not isinstance(v, str):
                v = json.dumps(v, ensure_ascii=False)
            sets.append(f"{col} = ?")
            vals.append(v)
        vals.append(job_id)
        self.mem.db.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE job_id = ?", vals)
        self.mem.db.commit()
        return self.get_job(job_id)  # type: ignore[return-value]

    def execute_job(
        self,
        job_id: str,
        fn: Callable[[Dict[str, Any]], Dict[str, Any]],
        *,
        approve: bool = False,
    ) -> Dict[str, Any]:
        """Exécute `fn(job)` de façon idempotente avec verrou budgétaire et limite de 3 tentatives."""
        job = self.get_job(job_id)
        if not job:
            raise KeyError(f"job inconnu : {job_id}")
        if job["status"] == "CANCELLED" or job["permission_decision"] == "DECLINE":
            raise RuntimeError(f"job refusé ({job['permission_decision']})")
        if job["status"] == "WAITING_APPROVAL" and not approve:
            raise RuntimeError("approbation humaine requise avant exécution (approve=True)")
        if int(job["retry_count"]) >= MAX_AUTO_RETRIES:
            self.transition(job_id, "WAITING_APPROVAL",
                            error=f"seuil de {MAX_AUTO_RETRIES} échecs atteint : analyse de cause racine requise")
            raise RuntimeError(f"job {job_id} bloqué après {MAX_AUTO_RETRIES} échecs (escalade requise)")

        cached = self.find_completed_by_idempotency(job["idempotency_key"])
        if cached and cached["job_id"] != job_id:
            outs = cached["outputs"]
            ohashes = cached["output_hashes"]
            return self.transition(
                job_id, "COMPLETED",
                started_at=now_iso(), completed_at=now_iso(),
                outputs=outs, output_hashes=ohashes,
                quality_results=cached.get("quality_results"),
                provenance={**job["provenance"], "reutilise_depuis": cached["job_id"]},
            )

        res_id: Optional[str] = None
        if float(job["budget_estime"]) > 0:
            res = self.reserve_budget(job_id, float(job["budget_estime"]), job["devise"],
                                      job["provider"], job.get("project_id"))
            res_id = res["reservation_id"]

        self.transition(job_id, "RUNNING", started_at=now_iso(), error=None)
        try:
            result = fn(job)
            outs = [str(Path(p).expanduser().resolve()) for p in (result.get("outputs") or [])]
            ohashes = {p: sha256_file(Path(p)) for p in outs if Path(p).is_file()}
            qres = result.get("quality_results")
            final_status = "COMPLETED"
            if isinstance(qres, dict) and qres.get("exit_code") == 2:
                final_status = "QUALITY_REJECTED"
            if res_id:
                self.release_reservation(res_id, actual_cost=result.get("actual_cost"), commit_expense=True)
            return self.transition(
                job_id, final_status,
                completed_at=now_iso(), outputs=outs, output_hashes=ohashes,
                quality_results=qres,
            )
        except Exception as exc:
            if res_id:
                self.release_reservation(res_id, commit_expense=False)
            new_retries = int(job["retry_count"]) + 1
            next_status = "WAITING_APPROVAL" if new_retries >= MAX_AUTO_RETRIES else "FAILED"
            self.transition(job_id, next_status, completed_at=now_iso(),
                            retry_count=new_retries, error=f"{type(exc).__name__}: {exc}")
            raise
