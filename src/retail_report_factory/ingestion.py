"""Ingestion: contract validation + bronze landing.

Bronze keeps the accepted record as JSON plus run metadata and a row hash,
so any silver/gold number can be traced back to the exact landed payload.
Quarantined records keep their raw payload and rejection reason.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from pathlib import Path

from .contracts import validate_batch

SOURCES = ["products", "stores", "product_versions", "store_versions",
           "promotions", "basket_lines", "returns",
           "inventory_snapshots", "competitor_prices"]


def row_hash(record: dict) -> str:
    payload = json.dumps(record, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def ingest_datasets(conn: sqlite3.Connection, datasets: dict[str, list[dict]],
                    run_id: str, ingested_at: str) -> dict:
    """Validate every dataset against its contract and land it in bronze."""
    summary: dict[str, dict] = {}
    for source in SOURCES:
        rows = datasets.get(source, [])
        result = validate_batch(source, rows)
        conn.executemany(
            f"INSERT INTO bronze_{source} (run_id, ingested_at, row_hash, payload)"
            " VALUES (?, ?, ?, ?)",
            [(run_id, ingested_at, row_hash(r), json.dumps(r, sort_keys=True))
             for r in result["accepted"]],
        )
        conn.executemany(
            "INSERT INTO quarantine (run_id, source, reason, raw_payload)"
            " VALUES (?, ?, ?, ?)",
            [(run_id, q["source"], q["reason"],
              json.dumps(q["raw"], sort_keys=True, default=str))
             for q in result["quarantined"]],
        )
        for event, count in result["drift_counts"].items():
            conn.execute(
                "INSERT INTO schema_drift_events (run_id, source, event, record_count)"
                " VALUES (?, ?, ?, ?)", (run_id, source, event, count))
        summary[source] = {
            "received": len(rows),
            "accepted": len(result["accepted"]),
            "quarantined": len(result["quarantined"]),
            "drift_events": result["drift_counts"],
        }
    conn.commit()
    return summary


def load_csv_directory(directory: str | Path) -> dict[str, list[dict]]:
    """Load ``<source>_sample.csv``-style files (or ``<source>.csv``) if present.

    This is the bring-your-own-extract path: the same contracts apply, so a
    v1-shaped POS extract with renamed columns is normalised on ingest.
    """
    directory = Path(directory)
    datasets: dict[str, list[dict]] = {}
    for source in SOURCES:
        for candidate in (directory / f"{source}.csv",
                          directory / f"{source}_sample.csv"):
            if candidate.exists():
                with candidate.open(newline="") as fh:
                    datasets[source] = list(csv.DictReader(fh))
                break
    return datasets
