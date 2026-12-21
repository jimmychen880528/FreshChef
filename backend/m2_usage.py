"""W2 Compose 的本機帳本，沿用 VLM 既有預留、估價及暫停規則。"""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from .m2.gemini_e_core import ReservationDenied

# 金額單位是十億分之一美元。沿用既有上限、單筆預留及驗收保留額。
BUDGET = 4_000_000_000
HOLD = 50_000_000
ACCEPTANCE_FLOOR = 15 * HOLD


def estimate(report):
    tokens = report["tokens"]
    values = [tokens.get(key) for key in ("input", "output", "thinking", "total")]
    if report["model_version"] != "gemini-3.6-flash":
        return None
    prompt, output, thinking, total = [x if type(x) is int and x >= 0 else None for x in values]
    if prompt is None or (total is None and (output is None or thinking is None)):
        return None
    input_rate, output_rate = ((750, 3750) if datetime.now(timezone.utc).date() < date(2027, 1, 1)
                               else (1500, 7500))
    return prompt * input_rate + max((output or 0) + (thinking or 0), (total or 0) - prompt) * output_rate


class LocalUsageLedger:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _transaction(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS m2_usage (
                request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE,
                charged INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                paused INTEGER NOT NULL DEFAULT 0, metadata TEXT)""")
            yield db

    def reserve(self, request_id, fingerprint, channel, *, retry=False):
        if channel != "verification" or retry:
            raise ReservationDenied()
        with self._transaction() as db:
            used, paused = db.execute("SELECT COALESCE(SUM(charged), 0), MAX(paused) FROM m2_usage").fetchone()
            if paused or used + HOLD > BUDGET - ACCEPTANCE_FLOOR:
                raise ReservationDenied()
            try:
                db.execute("""INSERT INTO m2_usage
                    (request_id, fingerprint, charged, status, created_at) VALUES (?, ?, ?, 'pending', ?)""",
                    (request_id, fingerprint, HOLD, datetime.now(timezone.utc).isoformat()))
            except sqlite3.IntegrityError as error:
                raise ReservationDenied() from error

    def settle(self, request_id, report):
        cost = estimate(report)
        http = report["http_status"]
        paused = http in (402, 429, 503) or (http == 200 and cost is None) or (cost is not None and cost > HOLD)
        # 記錄供應商狀態與用量，省略原文、圖片、金鑰與錯誤內文。
        metadata = {key: report[key] for key in ("http_status", "model_version", "finish_reason", "tokens", "api_ms")}
        with self._transaction() as db:
            changed = db.execute("""UPDATE m2_usage SET charged=?, status=?, paused=?, metadata=?
                WHERE request_id=? AND status='pending'""",
                (HOLD if cost is None else cost, report["status"], int(paused), json.dumps(metadata), request_id))
            if changed.rowcount != 1:
                raise RuntimeError("M2 帳本找不到處理中的請求")
        return {"estimated_usd": None if cost is None else cost / 1_000_000_000}
