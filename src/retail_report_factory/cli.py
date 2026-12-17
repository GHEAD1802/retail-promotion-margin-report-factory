"""CLI + pipeline orchestration.

Usage:
    PYTHONPATH=src python -m retail_report_factory.cli run --output-dir outputs/run
    PYTHONPATH=src python -m retail_report_factory.cli run --days 35 --stores 4 \
        --products 32 --baskets-per-store-day 12 --output-dir outputs/small
    PYTHONPATH=src python -m retail_report_factory.cli generate-sample \
        --output-dir data/samples

The full run: generate synthetic sources -> contract-validate + bronze ->
silver (SCD2) -> gold facts/marts -> DQ gates -> analytics + evidence ->
recommendations -> HTML/Markdown Decision Report + KPI JSON summary.
Everything is deterministic for a given seed/config.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from . import analytics, transformations
from .generator import GeneratorConfig, dataset_counts, generate_all
from .ingestion import ingest_datasets
from .report import write_reports


def run_pipeline(output_dir: str | Path, config: GeneratorConfig | None = None,
                 db_name: str = "retail_report_factory.db") -> dict:
    cfg = config or GeneratorConfig()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = f"RUN-{cfg.seed}-{cfg.days}d-{cfg.stores}s-{cfg.products}p"
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")

    datasets = generate_all(cfg)
    source_counts = dataset_counts(datasets)

    db_path = output_dir / db_name
    if db_path.exists():
        db_path.unlink()  # deterministic rebuild; bronze is reproducible
    conn = transformations.connect(db_path)
    try:
        transformations.create_schema(conn)
        conn.execute("INSERT INTO pipeline_runs VALUES (?, ?, NULL, ?, ?, 'running')",
                     (run_id, started, cfg.seed,
                      json.dumps({**asdict(cfg),
                                  "start_date": cfg.start_date.isoformat()})))
        conn.commit()

        ingest_summary = ingest_datasets(conn, datasets, run_id, started)
        for source, s in ingest_summary.items():
            transformations.record_lineage(
                conn, run_id, f"source:{source}", f"bronze_{source}",
                "Contract validation + bronze landing "
                f"({s['quarantined']} quarantined)", s["accepted"])
        conn.commit()

        silver_counts = transformations.build_silver(conn, run_id)
        gold_counts = transformations.build_gold_facts(conn, run_id)
        dq_results = transformations.run_dq_gates(conn, run_id)
        dq_status = transformations.dq_status_summary(dq_results)
        dq_passed = all(r["status"] == "PASS" for r in dq_results)

        promos = analytics.compute_promo_performance(conn, run_id, dq_status, dq_passed)
        leakage = analytics.compute_leakage(conn, run_id, dq_status)
        returns_info = analytics.returns_pattern(conn, run_id, dq_status)
        stockouts = analytics.compute_stockout_risk(conn, run_id, dq_status)
        kpis = analytics.kpi_summary(conn, run_id, dq_status, leakage["total"])
        recommendations = analytics.build_recommendations(
            conn, run_id, dq_status, promos, leakage, stockouts, returns_info)

        category_kpis = [dict(r) for r in conn.execute(
            "SELECT * FROM mart_category_kpi ORDER BY charged_sales DESC")]
        leaking_promos = [dict(r) for r in conn.execute(
            "SELECT * FROM gold_margin_leakage_by_promo"
            " WHERE promo_id <> '(no promotion)'"
            " ORDER BY leakage_amount DESC LIMIT 25")]
        lineage = [dict(r) for r in conn.execute(
            "SELECT source_object, target_object, transformation, row_count"
            " FROM lineage_edges WHERE run_id = ? ORDER BY rowid", (run_id,))]
        drift_summary = {src: s["drift_events"] for src, s in ingest_summary.items()
                         if s["drift_events"]}
        layer_counts = {**silver_counts, **gold_counts,
                        "gold_promo_performance": len(promos),
                        "gold_recommendations": len(recommendations),
                        "evidence_registry": conn.execute(
                            "SELECT COUNT(*) FROM evidence_registry").fetchone()[0]}

        ctx = {
            "run_id": run_id, "seed": cfg.seed, "kpis": kpis,
            "category_kpis": category_kpis, "promos": promos,
            "leaking_promos": leaking_promos, "leakage": leakage,
            "returns_info": returns_info, "stockouts": stockouts,
            "recommendations": recommendations, "dq_results": dq_results,
            "dq_status": dq_status, "drift_summary": drift_summary,
            "source_counts": source_counts, "layer_counts": layer_counts,
            "lineage": lineage,
        }
        report_paths = write_reports(output_dir, ctx)

        summary = {
            "run_id": run_id, "seed": cfg.seed,
            "synthetic_data": True,
            "source_counts": source_counts,
            "total_source_events": sum(source_counts.values()),
            "ingest_summary": ingest_summary,
            "layer_counts": layer_counts,
            "dq_status": dq_status,
            "dq_results": dq_results,
            "kpis": kpis,
            "leakage_by_type": leakage["by_type"],
            "returns_pattern": returns_info,
            "recommendations": recommendations,
            "database": str(db_path),
            "reports": report_paths,
        }
        (output_dir / "kpi_summary.json").write_text(
            json.dumps(summary, indent=2, default=str))

        conn.execute("UPDATE pipeline_runs SET finished_at = ?, status = 'succeeded'"
                     " WHERE run_id = ?",
                     (datetime.now(timezone.utc).isoformat(timespec="seconds"), run_id))
        conn.commit()
        return summary
    finally:
        conn.close()


def generate_sample(output_dir: str | Path) -> dict[str, int]:
    """Write small committed sample CSVs from a small-scale config."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    datasets = generate_all(GeneratorConfig(
        days=35, stores=4, products=32, baskets_per_store_day=12))
    limits = {"products": 32, "stores": 4, "promotions": 16,
              "basket_lines": 200, "returns": 100,
              "inventory_snapshots": 200, "competitor_prices": 200}
    written = {}
    for name, limit in limits.items():
        rows = datasets[name][:limit]
        with (output_dir / f"{name}_sample.csv").open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        written[name] = len(rows)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="retail_report_factory",
        description="Retail promotion cannibalization + margin-leakage "
                    "Decision Report Factory (synthetic data, stdlib only).")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Generate data and build the full report")
    run.add_argument("--output-dir", default="outputs/run")
    run.add_argument("--seed", type=int, default=42)
    run.add_argument("--days", type=int, default=90)
    run.add_argument("--stores", type=int, default=12)
    run.add_argument("--products", type=int, default=120)
    run.add_argument("--baskets-per-store-day", type=int, default=28)

    sample = sub.add_parser("generate-sample", help="Write small sample CSVs")
    sample.add_argument("--output-dir", default="data/samples")

    args = parser.parse_args(argv)
    if args.command == "generate-sample":
        written = generate_sample(args.output_dir)
        print(json.dumps({"sample_rows_written": written}, indent=2))
        return 0

    config = GeneratorConfig(seed=args.seed, days=args.days, stores=args.stores,
                             products=args.products,
                             baskets_per_store_day=args.baskets_per_store_day)
    summary = run_pipeline(args.output_dir, config)
    print(json.dumps({
        "run_id": summary["run_id"],
        "synthetic_data": True,
        "total_source_events": summary["total_source_events"],
        "source_counts": summary["source_counts"],
        "dq_status": summary["dq_status"],
        "kpis": summary["kpis"],
        "leakage_by_type": summary["leakage_by_type"],
        "recommendations": len(summary["recommendations"]),
        "database": summary["database"],
        "reports": summary["reports"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
