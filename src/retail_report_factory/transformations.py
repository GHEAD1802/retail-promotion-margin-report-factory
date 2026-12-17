"""Medallion transformations in SQLite: bronze -> silver -> gold.

Bronze: raw accepted payloads (JSON) + run metadata + row hash.
Silver: typed, deduplicated, conformed tables; SCD Type 2 product/store
        dimensions built from versioned source records.
Gold:   enriched facts (point-in-time dimension joins), KPI marts (SQL
        views from sql/gold_marts.sql) and analytics tables populated by
        analytics.py.

Lineage and data-quality results are first-class tables, not log lines:
every layer transition records a lineage edge, and every DQ gate records
its observed value, threshold and pass/fail status for the run.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .ingestion import SOURCES

METADATA_DDL = """
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY, started_at TEXT, finished_at TEXT,
    seed INTEGER, config_json TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS lineage_edges (
    run_id TEXT, source_object TEXT, target_object TEXT,
    transformation TEXT, row_count INTEGER);
CREATE TABLE IF NOT EXISTS dq_results (
    run_id TEXT, check_name TEXT, object_name TEXT, status TEXT,
    observed TEXT, threshold TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS quarantine (
    run_id TEXT, source TEXT, reason TEXT, raw_payload TEXT);
CREATE TABLE IF NOT EXISTS schema_drift_events (
    run_id TEXT, source TEXT, event TEXT, record_count INTEGER);
CREATE TABLE IF NOT EXISTS evidence_registry (
    evidence_id TEXT PRIMARY KEY, run_id TEXT, metric_name TEXT,
    metric_value REAL, unit TEXT, source_objects TEXT,
    supporting_record_count INTEGER, sample_record_ids TEXT,
    dq_status TEXT, confidence TEXT, method_note TEXT);
"""

SILVER_DDL = """
CREATE TABLE IF NOT EXISTS dim_product_scd2 (
    product_sk INTEGER PRIMARY KEY, sku TEXT, product_name TEXT,
    category TEXT, subcategory TEXT, brand TEXT, base_price REAL,
    unit_cost REAL, valid_from TEXT, valid_to TEXT, is_current INTEGER);
CREATE TABLE IF NOT EXISTS dim_store_scd2 (
    store_sk INTEGER PRIMARY KEY, store_id TEXT, store_name TEXT,
    region TEXT, format TEXT, valid_from TEXT, valid_to TEXT,
    is_current INTEGER);
CREATE TABLE IF NOT EXISTS silver_promotions (
    promo_id TEXT PRIMARY KEY, sku TEXT, category TEXT, subcategory TEXT,
    start_date TEXT, end_date TEXT, discount_pct REAL, promo_type TEXT,
    vendor_funding_pct REAL);
CREATE TABLE IF NOT EXISTS silver_basket_lines (
    line_id TEXT PRIMARY KEY, transaction_id TEXT, sale_date TEXT,
    store_id TEXT, sku TEXT, customer_id TEXT, quantity INTEGER,
    base_unit_price REAL, expected_unit_price REAL, charged_unit_price REAL,
    unit_cost REAL, promo_id TEXT, promo_discount_pct REAL,
    loyalty_discount_pct REAL, channel TEXT);
CREATE TABLE IF NOT EXISTS silver_returns (
    return_id TEXT PRIMARY KEY, line_id TEXT, transaction_id TEXT,
    return_date TEXT, store_id TEXT, sku TEXT, customer_id TEXT,
    quantity_returned INTEGER, refund_unit_price REAL,
    charged_unit_price REAL, promo_id TEXT, reason TEXT, condition TEXT);
CREATE TABLE IF NOT EXISTS silver_inventory_snapshots (
    snapshot_date TEXT, store_id TEXT, sku TEXT, on_hand_units INTEGER,
    reorder_point INTEGER, lead_time_days INTEGER);
CREATE TABLE IF NOT EXISTS silver_competitor_prices (
    price_date TEXT, competitor TEXT, sku TEXT, competitor_unit_price REAL);
"""

GOLD_DDL = """
CREATE TABLE IF NOT EXISTS gold_fact_basket_line (
    line_id TEXT PRIMARY KEY, transaction_id TEXT, sale_date TEXT,
    store_id TEXT, sku TEXT, product_sk INTEGER, store_sk INTEGER,
    category TEXT, subcategory TEXT, customer_id TEXT, quantity INTEGER,
    base_unit_price REAL, expected_unit_price REAL, charged_unit_price REAL,
    policy_expected_unit_price REAL, unit_cost REAL, promo_id TEXT,
    promo_discount_pct REAL, loyalty_discount_pct REAL,
    expected_sales REAL, charged_sales REAL, cost_amount REAL,
    margin_amount REAL, leakage_type TEXT, leakage_amount REAL,
    overcharge_amount REAL);
CREATE TABLE IF NOT EXISTS gold_fact_returns (
    return_id TEXT PRIMARY KEY, line_id TEXT, return_date TEXT,
    store_id TEXT, sku TEXT, category TEXT, customer_id TEXT,
    quantity_returned INTEGER, refund_amount REAL,
    expected_refund_amount REAL, refund_excess_leakage REAL,
    condition TEXT, promo_id TEXT);
CREATE TABLE IF NOT EXISTS gold_promo_performance (
    promo_id TEXT PRIMARY KEY, sku TEXT, category TEXT, subcategory TEXT,
    start_date TEXT, end_date TEXT, discount_pct REAL, promo_days INTEGER,
    baseline_days INTEGER, promoted_units_per_day REAL,
    baseline_units_per_day REAL, lift_pct REAL,
    substitute_units_per_day REAL, substitute_baseline_per_day REAL,
    substitute_change_pct REAL, cannibalization_ratio REAL,
    category_units_per_day REAL, category_baseline_per_day REAL,
    incremental_category_units REAL, promo_charged_sales REAL,
    promo_margin REAL, baseline_margin_per_day REAL,
    incremental_margin_estimate REAL, leakage_amount REAL,
    leakage_rate REAL, confidence TEXT, evidence_id TEXT);
CREATE TABLE IF NOT EXISTS gold_margin_leakage_by_promo (
    promo_id TEXT, sku TEXT, category TEXT, leakage_type TEXT,
    line_count INTEGER, leakage_amount REAL, charged_sales REAL,
    leakage_rate REAL);
CREATE TABLE IF NOT EXISTS gold_stockout_risk (
    store_id TEXT, sku TEXT, category TEXT, snapshot_date TEXT,
    on_hand_units INTEGER, avg_daily_units_14d REAL, days_of_cover REAL,
    lead_time_days INTEGER, risk_level TEXT, risk_score REAL,
    evidence_id TEXT);
CREATE TABLE IF NOT EXISTS gold_recommendations (
    recommendation_id TEXT PRIMARY KEY, priority TEXT, category TEXT,
    title TEXT, action TEXT, rationale TEXT, evidence_ids TEXT,
    confidence TEXT, dq_status TEXT, expected_effect TEXT);
"""

MART_SQL_FALLBACK = """
CREATE VIEW IF NOT EXISTS mart_category_kpi AS
SELECT category,
       COUNT(*) AS line_count,
       SUM(quantity) AS units,
       ROUND(SUM(charged_sales), 2) AS charged_sales,
       ROUND(SUM(margin_amount), 2) AS margin_amount,
       ROUND(100.0 * SUM(margin_amount) / NULLIF(SUM(charged_sales), 0), 2)
           AS margin_pct,
       ROUND(SUM(leakage_amount), 2) AS leakage_amount,
       ROUND(100.0 * SUM(leakage_amount) / NULLIF(SUM(expected_sales), 0), 3)
           AS leakage_rate_pct
FROM gold_fact_basket_line GROUP BY category;
CREATE VIEW IF NOT EXISTS mart_store_kpi AS
SELECT store_id,
       COUNT(*) AS line_count,
       SUM(quantity) AS units,
       ROUND(SUM(charged_sales), 2) AS charged_sales,
       ROUND(SUM(margin_amount), 2) AS margin_amount,
       ROUND(SUM(leakage_amount), 2) AS leakage_amount
FROM gold_fact_basket_line GROUP BY store_id;
CREATE VIEW IF NOT EXISTS mart_daily_sales AS
SELECT sale_date,
       COUNT(*) AS line_count,
       SUM(quantity) AS units,
       ROUND(SUM(charged_sales), 2) AS charged_sales,
       ROUND(SUM(margin_amount), 2) AS margin_amount,
       ROUND(SUM(leakage_amount), 2) AS leakage_amount
FROM gold_fact_basket_line GROUP BY sale_date;
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(METADATA_DDL)
    for source in SOURCES:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS bronze_{source} ("
            "run_id TEXT, ingested_at TEXT, row_hash TEXT, payload TEXT)")
    conn.executescript(SILVER_DDL)
    conn.executescript(GOLD_DDL)
    conn.commit()


def record_lineage(conn, run_id, source, target, transformation, row_count):
    conn.execute(
        "INSERT INTO lineage_edges VALUES (?, ?, ?, ?, ?)",
        (run_id, source, target, transformation, int(row_count)))


def _bronze_rows(conn, source: str, run_id: str) -> list[dict]:
    cur = conn.execute(
        f"SELECT payload FROM bronze_{source} WHERE run_id = ? ORDER BY rowid",
        (run_id,))
    return [json.loads(r[0]) for r in cur.fetchall()]


def _build_scd2(conn, versions: list[dict], table: str, key: str,
                columns: list[str]) -> int:
    """Build an SCD2 dimension from versioned records (valid_from/to/current)."""
    by_key: dict[str, list[dict]] = {}
    for v in versions:
        by_key.setdefault(v[key], []).append(v)
    rows = []
    sk = 0
    for key_value in sorted(by_key):
        history = sorted(by_key[key_value], key=lambda r: r["effective_from"])
        # Collapse duplicate effective dates, keeping the last record.
        deduped: list[dict] = []
        for rec in history:
            if deduped and deduped[-1]["effective_from"] == rec["effective_from"]:
                deduped[-1] = rec
            else:
                deduped.append(rec)
        for i, rec in enumerate(deduped):
            sk += 1
            valid_from = rec["effective_from"]
            if i + 1 < len(deduped):
                nxt = date.fromisoformat(deduped[i + 1]["effective_from"])
                valid_to = (nxt - timedelta(days=1)).isoformat()
                is_current = 0
            else:
                valid_to, is_current = "9999-12-31", 1
            rows.append(tuple([sk] + [rec[c] for c in columns]
                              + [valid_from, valid_to, is_current]))
    placeholders = ", ".join("?" * (len(columns) + 4))
    conn.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
    return len(rows)


def build_silver(conn: sqlite3.Connection, run_id: str) -> dict[str, int]:
    counts: dict[str, int] = {}

    n = _build_scd2(conn, _bronze_rows(conn, "product_versions", run_id),
                    "dim_product_scd2", "sku",
                    ["sku", "product_name", "category", "subcategory", "brand",
                     "base_price", "unit_cost"])
    counts["dim_product_scd2"] = n
    record_lineage(conn, run_id, "bronze_product_versions", "dim_product_scd2",
                   "SCD2 build from versioned product records", n)

    n = _build_scd2(conn, _bronze_rows(conn, "store_versions", run_id),
                    "dim_store_scd2", "store_id",
                    ["store_id", "store_name", "region", "format"])
    counts["dim_store_scd2"] = n
    record_lineage(conn, run_id, "bronze_store_versions", "dim_store_scd2",
                   "SCD2 build from versioned store records", n)

    simple = {
        "promotions": ("silver_promotions",
                       ["promo_id", "sku", "category", "subcategory", "start_date",
                        "end_date", "discount_pct", "promo_type",
                        "vendor_funding_pct"]),
        "returns": ("silver_returns",
                    ["return_id", "line_id", "transaction_id", "return_date",
                     "store_id", "sku", "customer_id", "quantity_returned",
                     "refund_unit_price", "charged_unit_price", "promo_id",
                     "reason", "condition"]),
        "inventory_snapshots": ("silver_inventory_snapshots",
                                ["snapshot_date", "store_id", "sku",
                                 "on_hand_units", "reorder_point",
                                 "lead_time_days"]),
        "competitor_prices": ("silver_competitor_prices",
                              ["price_date", "competitor", "sku",
                               "competitor_unit_price"]),
    }
    for source, (table, cols) in simple.items():
        rows = _bronze_rows(conn, source, run_id)
        conn.executemany(
            f"INSERT OR IGNORE INTO {table} ({', '.join(cols)})"
            f" VALUES ({', '.join('?' * len(cols))})",
            [tuple(r[c] for c in cols) for r in rows])
        counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        record_lineage(conn, run_id, f"bronze_{source}", table,
                       "Type, conform, deduplicate on natural key", counts[table])

    # Basket lines: explicit dedupe on line_id so duplicates are counted,
    # not silently swallowed by INSERT OR IGNORE.
    cols = ["line_id", "transaction_id", "sale_date", "store_id", "sku",
            "customer_id", "quantity", "base_unit_price", "expected_unit_price",
            "charged_unit_price", "unit_cost", "promo_id", "promo_discount_pct",
            "loyalty_discount_pct", "channel"]
    seen: set[str] = set()
    deduped, duplicates = [], 0
    for r in _bronze_rows(conn, "basket_lines", run_id):
        if r["line_id"] in seen:
            duplicates += 1
            continue
        seen.add(r["line_id"])
        deduped.append(tuple(r[c] for c in cols))
    conn.executemany(
        f"INSERT INTO silver_basket_lines ({', '.join(cols)})"
        f" VALUES ({', '.join('?' * len(cols))})", deduped)
    counts["silver_basket_lines"] = len(deduped)
    counts["duplicate_basket_lines_dropped"] = duplicates
    record_lineage(conn, run_id, "bronze_basket_lines", "silver_basket_lines",
                   f"Type + dedupe on line_id ({duplicates} duplicates dropped)",
                   len(deduped))
    conn.commit()
    return counts


def build_gold_facts(conn: sqlite3.Connection, run_id: str) -> dict[str, int]:
    """Enriched facts with point-in-time SCD2 joins and leakage classification.

    Leakage policy assumption (labelled in the report): loyalty discounts
    must not stack on a promotion, so the policy-expected price on a
    promoted line is the promotion price; on a non-promoted line it is the
    base price after any loyalty discount. Charged below policy-expected is
    leakage (stacking if a loyalty discount explains it on a promoted line,
    otherwise a price mismatch). Charged above is tracked as overcharge,
    never netted against leakage.
    """
    conn.execute("""
        INSERT INTO gold_fact_basket_line
        SELECT
            s.line_id, s.transaction_id, s.sale_date, s.store_id, s.sku,
            p.product_sk, st.store_sk, p.category, p.subcategory,
            s.customer_id, s.quantity, s.base_unit_price,
            s.expected_unit_price, s.charged_unit_price,
            CASE WHEN s.promo_id <> '' THEN s.expected_unit_price
                 ELSE ROUND(s.expected_unit_price * (1 - s.loyalty_discount_pct), 2)
            END AS policy_expected,
            s.unit_cost, s.promo_id, s.promo_discount_pct,
            s.loyalty_discount_pct,
            ROUND(s.expected_unit_price * s.quantity, 2),
            ROUND(s.charged_unit_price * s.quantity, 2),
            ROUND(s.unit_cost * s.quantity, 2),
            ROUND((s.charged_unit_price - s.unit_cost) * s.quantity, 2),
            CASE
                WHEN s.promo_id <> '' AND s.loyalty_discount_pct > 0
                     AND s.charged_unit_price < s.expected_unit_price - 0.005
                    THEN 'discount_stacking'
                WHEN s.charged_unit_price <
                     (CASE WHEN s.promo_id <> '' THEN s.expected_unit_price
                           ELSE ROUND(s.expected_unit_price
                                      * (1 - s.loyalty_discount_pct), 2) END) - 0.01
                    THEN 'price_mismatch_undercharge'
                WHEN s.charged_unit_price >
                     (CASE WHEN s.promo_id <> '' THEN s.expected_unit_price
                           ELSE ROUND(s.expected_unit_price
                                      * (1 - s.loyalty_discount_pct), 2) END) + 0.01
                    THEN 'price_mismatch_overcharge'
                ELSE 'none' END,
            ROUND(MAX((CASE WHEN s.promo_id <> '' THEN s.expected_unit_price
                            ELSE ROUND(s.expected_unit_price
                                       * (1 - s.loyalty_discount_pct), 2) END)
                      - s.charged_unit_price, 0) * s.quantity, 2),
            ROUND(MAX(s.charged_unit_price -
                      (CASE WHEN s.promo_id <> '' THEN s.expected_unit_price
                            ELSE ROUND(s.expected_unit_price
                                       * (1 - s.loyalty_discount_pct), 2) END),
                      0) * s.quantity, 2)
        FROM silver_basket_lines s
        JOIN dim_product_scd2 p
          ON p.sku = s.sku AND s.sale_date BETWEEN p.valid_from AND p.valid_to
        JOIN dim_store_scd2 st
          ON st.store_id = s.store_id
         AND s.sale_date BETWEEN st.valid_from AND st.valid_to
    """)
    n_lines = conn.execute("SELECT COUNT(*) FROM gold_fact_basket_line").fetchone()[0]
    record_lineage(conn, run_id, "silver_basket_lines+dim_product_scd2+dim_store_scd2",
                   "gold_fact_basket_line",
                   "Point-in-time SCD2 joins; margin + leakage classification",
                   n_lines)

    conn.execute("""
        INSERT INTO gold_fact_returns
        SELECT r.return_id, r.line_id, r.return_date, r.store_id, r.sku,
               p.category, r.customer_id, r.quantity_returned,
               ROUND(r.refund_unit_price * r.quantity_returned, 2),
               ROUND(r.charged_unit_price * r.quantity_returned, 2),
               ROUND(MAX(r.refund_unit_price - r.charged_unit_price, 0)
                     * r.quantity_returned, 2),
               r.condition, r.promo_id
        FROM silver_returns r
        JOIN dim_product_scd2 p ON p.sku = r.sku AND p.is_current = 1
    """)
    n_ret = conn.execute("SELECT COUNT(*) FROM gold_fact_returns").fetchone()[0]
    record_lineage(conn, run_id, "silver_returns", "gold_fact_returns",
                   "Refund vs price-paid comparison (excess = returns leakage)",
                   n_ret)

    # KPI marts: execute the versioned SQL model file when present so the
    # .sql files are the real definition, with an embedded fallback.
    sql_path = Path(__file__).resolve().parents[2] / "sql" / "gold_marts.sql"
    mart_sql = sql_path.read_text() if sql_path.exists() else MART_SQL_FALLBACK
    conn.executescript(mart_sql)
    for view in ("mart_category_kpi", "mart_store_kpi", "mart_daily_sales"):
        record_lineage(conn, run_id, "gold_fact_basket_line", view,
                       "SQL mart view (sql/gold_marts.sql)",
                       conn.execute(f"SELECT COUNT(*) FROM {view}").fetchone()[0])
    conn.commit()
    return {"gold_fact_basket_line": n_lines, "gold_fact_returns": n_ret}


def run_dq_gates(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    """Data-quality gates. Each gate records observed vs threshold + status.

    A failed gate does not abort the run; it downgrades the DQ status that
    travels with every KPI/recommendation in the report (evidence-linked
    honesty rather than a silent pass).
    """
    checks: list[tuple[str, str, str, str, bool, str]] = []

    def scalar(sql: str):
        return conn.execute(sql).fetchone()[0]

    n_silver = scalar("SELECT COUNT(*) FROM silver_basket_lines")
    n_gold = scalar("SELECT COUNT(*) FROM gold_fact_basket_line")
    checks.append(("row_count_positive", "silver_basket_lines", str(n_silver),
                   "> 0", n_silver > 0, "Basket lines landed in silver"))
    checks.append(("gold_matches_silver", "gold_fact_basket_line",
                   f"{n_gold} vs silver {n_silver}", "equal",
                   n_gold == n_silver,
                   "Every silver line joined to SCD2 dims exactly once"))
    dupes = scalar("SELECT COUNT(*) FROM (SELECT line_id FROM silver_basket_lines"
                   " GROUP BY line_id HAVING COUNT(*) > 1)")
    checks.append(("line_id_unique", "silver_basket_lines", str(dupes), "0",
                   dupes == 0, "No duplicate line_id after dedupe"))
    orphan_sku = scalar(
        "SELECT COUNT(*) FROM silver_basket_lines s WHERE NOT EXISTS"
        " (SELECT 1 FROM dim_product_scd2 p WHERE p.sku = s.sku)")
    checks.append(("referential_sku", "silver_basket_lines", str(orphan_sku),
                   "0", orphan_sku == 0, "Every line SKU exists in product dim"))
    orphan_store = scalar(
        "SELECT COUNT(*) FROM silver_basket_lines s WHERE NOT EXISTS"
        " (SELECT 1 FROM dim_store_scd2 st WHERE st.store_id = s.store_id)")
    checks.append(("referential_store", "silver_basket_lines", str(orphan_store),
                   "0", orphan_store == 0, "Every line store exists in store dim"))
    bad_price = scalar("SELECT COUNT(*) FROM silver_basket_lines"
                       " WHERE charged_unit_price < 0 OR expected_unit_price <= 0"
                       " OR quantity <= 0")
    checks.append(("price_quantity_sane", "silver_basket_lines", str(bad_price),
                   "0", bad_price == 0, "No negative prices / non-positive qty"))
    bad_promo = scalar("SELECT COUNT(*) FROM silver_promotions"
                       " WHERE end_date < start_date OR discount_pct NOT BETWEEN 0 AND 0.9")
    checks.append(("promo_dates_discount_sane", "silver_promotions",
                   str(bad_promo), "0", bad_promo == 0,
                   "Promotion windows and discounts are sane"))
    orphan_ret = scalar(
        "SELECT COUNT(*) FROM silver_returns r WHERE NOT EXISTS"
        " (SELECT 1 FROM silver_basket_lines s WHERE s.line_id = r.line_id)")
    checks.append(("returns_reference_lines", "silver_returns", str(orphan_ret),
                   "0", orphan_ret == 0, "Every return references a sold line"))
    neg_stock = scalar("SELECT COUNT(*) FROM silver_inventory_snapshots"
                       " WHERE on_hand_units < 0")
    checks.append(("inventory_non_negative", "silver_inventory_snapshots",
                   str(neg_stock), "0", neg_stock == 0, "On-hand never negative"))
    quarantined = scalar(f"SELECT COUNT(*) FROM quarantine WHERE run_id = '{run_id}'")
    received = n_silver + quarantined
    q_rate = (quarantined / received) if received else 0.0
    checks.append(("quarantine_rate", "quarantine", f"{q_rate:.4%}", "< 1%",
                   q_rate < 0.01,
                   f"{quarantined} records quarantined by data contracts"))
    scd2_overlap = scalar(
        "SELECT COUNT(*) FROM dim_product_scd2 a JOIN dim_product_scd2 b"
        " ON a.sku = b.sku AND a.product_sk < b.product_sk"
        " AND a.valid_from <= b.valid_to AND b.valid_from <= a.valid_to")
    checks.append(("scd2_no_overlap", "dim_product_scd2", str(scd2_overlap), "0",
                   scd2_overlap == 0, "SCD2 validity windows never overlap"))

    results = []
    for name, obj, observed, threshold, passed, detail in checks:
        status = "PASS" if passed else "FAIL"
        conn.execute("INSERT INTO dq_results VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (run_id, name, obj, status, observed, threshold, detail))
        results.append({"check_name": name, "object_name": obj, "status": status,
                        "observed": observed, "threshold": threshold,
                        "detail": detail})
    conn.commit()
    return results


def dq_status_summary(results: list[dict]) -> str:
    failed = [r for r in results if r["status"] != "PASS"]
    if not failed:
        return f"PASS ({len(results)}/{len(results)} gates)"
    return (f"DEGRADED ({len(results) - len(failed)}/{len(results)} gates pass; "
            f"failed: {', '.join(r['check_name'] for r in failed)})")
