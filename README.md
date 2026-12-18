# Retail Promotion Cannibalization + Margin-Leakage Detector

### An evidence-linked **Decision Report Factory** for category managers

> **⚠️ SYNTHETIC DATA — independent personal portfolio project.**
> Every product, store, customer, price and event is invented by a
> deterministic generator, and the leakage/cannibalization patterns are
> deliberately injected so the detectors have something to find. Detecting
> them again is a pipeline correctness check, **not** a real-world finding.
> Promotion lift is **observational** (pre-period baseline), not causal
> proof. This project makes no claim about any real retailer, production
> scale, or guaranteed business impact.

---

## The industry problem

Retail promotions are one of the largest discretionary margin spends in
grocery/general retail, and they are routinely judged on the promoted SKU's
sales spike alone. That view hides three expensive failure modes:

1. **Cannibalization** — the promoted SKU's gain is partly (or mostly)
   borrowed from full-price substitutes in the same subcategory. The
   category sells the same units at a lower average margin, and the
   promotion looks like a success in every SKU-level report.
2. **Margin leakage** — discount stacking (loyalty/coupon discounts applied
   on top of a promotion against policy), POS price-file mismatches
   (charged price ≠ expected price with no discount explaining it), and
   returns refunded above the price paid. Each is small per transaction
   and material in aggregate — and invisible unless expected price is
   modelled line by line.
3. **Stockouts during promotions** — funding a discount on a SKU that is
   out of stock in the stores where demand lands wastes the spend and the
   shopper trip.

Category managers typically receive these signals, if at all, from
disconnected reports with no shared definitions, no data-quality status,
and no way to trace a recommendation back to the records behind it.

## The distinctive angle: evidence-linked decisions

Most portfolio pipelines stop at "data in, dashboard out." This one is built
around a **Decision Report Factory**: every KPI and every recommendation in
the generated category-manager report carries

- an **evidence ID** (`EV-PROMO-049`, `EV-LEAK-DISCOUNT_STACKING`, …) that
  resolves in an `evidence_registry` table to the metric value, source
  tables, supporting-record count, and sample record IDs;
- a **confidence label** derived from evidence volume, baseline length and
  data-quality status — deliberately capped at
  *"Medium-High (observational)"*, because a pre-period baseline never
  earns causal confidence;
- the run's **data-quality status** (11 recorded DQ gates; a failed gate
  degrades the status that travels with every number instead of failing
  silently);
- a **lineage footer**: run ID, seed, source counts, layer row counts, and
  every bronze→silver→gold lineage edge with row counts.

No orphan numbers, no recommendation without receipts.

## What it does

A deterministic synthetic generator produces **~120k events** at default
scale (90 days × 12 stores × 120 SKUs: 70,568 basket lines, 1,455 returns,
43,200 inventory snapshots, 4,680 competitor prices, 60 promotions — exact
counts for seed 42 below). The pipeline then:

1. **Contracts & ingestion** — each source has an explicit data contract.
   Schema drift is handled by policy: renamed fields (v1 POS extract:
   `price_paid` → `charged_unit_price`) are normalised and logged, unknown
   fields are dropped and logged, missing optional fields are defaulted,
   and missing-required / out-of-range records are **quarantined with a
   reason** — never silently dropped.
2. **Medallion layers in SQLite** — bronze (contract-validated JSON payload
   + row hash + run metadata), silver (typed, deduplicated, conformed;
   **SCD Type 2** product/store dimensions from versioned records), gold
   (enriched facts with point-in-time SCD2 joins, KPI marts as SQL views).
3. **Analytics** — promotion lift vs cannibalization, margin-leakage
   detection by type, concentrated-returns screening, stockout risk
   scoring, competitor price index.
4. **Report generation** — a category-manager Decision Report in HTML +
   Markdown, plus a machine-readable `kpi_summary.json`.

Core stack is **Python standard library + SQLite only** — zero dependencies,
runs anywhere Python 3.11+ does. Optional dbt-style SQL / Airflow / Kafka /
PySpark sketches live in `examples/` and `sql/`, **clearly labelled not
executed**; they show the scale-out path, not claimed experience.

## Architecture

```mermaid
flowchart LR
    GEN["Deterministic synthetic<br/>generator (seeded)"] --> CON["Data contracts<br/>drift handling + quarantine"]
    CON --> BR["Bronze<br/>JSON payload + row hash"]
    BR --> SI["Silver<br/>typed, deduped, SCD2 dims"]
    SI --> GO["Gold facts<br/>point-in-time joins"]
    GO --> MART["KPI marts<br/>(SQL views)"]
    GO --> ANA["Analytics<br/>lift / cannibalization /<br/>leakage / stockout"]
    ANA --> EV["Evidence registry<br/>EV-* IDs, confidence, DQ"]
    ANA --> REC["Recommendations"]
    EV --> RPT["Decision Report<br/>HTML + Markdown"]
    REC --> RPT
    MART --> RPT
    DQ["DQ gates (11)"] --> EV
    LIN["Lineage edges"] --> RPT
```

## Data model

| Layer | Objects |
|---|---|
| Sources (synthetic) | products, stores, product/store versions, promotions, basket lines, returns, inventory snapshots, competitor prices |
| Bronze | `bronze_<source>` (run_id, ingested_at, row_hash, payload JSON), `quarantine`, `schema_drift_events` |
| Silver | `dim_product_scd2`, `dim_store_scd2` (valid_from/valid_to/is_current), `silver_promotions`, `silver_basket_lines` (deduped on line_id), `silver_returns`, `silver_inventory_snapshots`, `silver_competitor_prices` |
| Gold | `gold_fact_basket_line` (margin + leakage classification), `gold_fact_returns` (refund excess), `gold_promo_performance`, `gold_margin_leakage_by_promo`, `gold_stockout_risk`, `gold_recommendations` |
| Marts (SQL views) | `mart_category_kpi`, `mart_store_kpi`, `mart_daily_sales` (`sql/gold_marts.sql`, executed) |
| Metadata | `pipeline_runs`, `lineage_edges`, `dq_results`, `evidence_registry` |

## Algorithms

**Promotion lift vs cannibalization (observational).** For each promotion:
units/day during the promotion vs units/day in the 14 days before it, for
(a) the promoted SKU, (b) substitutes = other SKUs in the same subcategory,
(c) the whole category.

```
lift %                = (promo units/day − baseline units/day) / baseline units/day
cannibalization ratio = max(−substitute change/day, 0) / promoted gain/day
incremental margin ≈ promo margin + vendor-funding credit
                     − baseline margin/day × promo days
```

A ratio near 0 means substitutes were unaffected; near 1 means the gain was
mostly borrowed; above 1 means substitutes lost more than the promoted SKU
gained. **Limits, stated in every report:** no control group, no matching,
no seasonality/weekend/competitor/concurrent-promotion adjustment. This is
a screening signal for investigation or a controlled test — not causal
proof.

**Margin leakage.** A policy-expected price is modelled per line
(assumption, labelled everywhere: *loyalty discounts must not stack on a
promotion*):

```
policy_expected = expected price                          if promoted
                = expected × (1 − loyalty discount)       otherwise
discount_stacking            promoted + loyalty > 0 + charged < expected
price_mismatch_undercharge   charged < policy_expected, unexplained
price_mismatch_overcharge    charged > policy_expected (tracked separately,
                             never netted against leakage)
returns refund excess        refund unit price − charged unit price, if > 0
leakage rate = leakage ÷ ALL expected sales for the promo/SKU
               (not just leaking lines — that would inflate the rate ~50×)
```

**Concentrated returns.** Customers with ≥5 returns and returns ≥15% of
their purchase lines are flagged as a *segment* for policy review
(refund-to-original-tender, refund-at-price-paid). Explicitly a screening
pattern requiring human review, never an individual accusation.

**Stockout risk.** Latest on-hand per store/SKU ÷ trailing-14-day average
daily units = days of cover, scored against replenishment lead time
(CRITICAL < 0.5× lead time … LOW ≥ 2×).

**Confidence.** From supporting-record count + baseline length + DQ status;
capped at "Medium-High (observational)" by design.

**Recommendations** are rule-based and evidence-linked: rework/drop
high-cannibalization + non-positive-incremental-margin promotions, repeat
low-cannibalization positive-margin patterns (with a holdout next time),
enforce no-stacking at POS, audit the price file, review returns policy for
the flagged segment, expedite replenishment for HIGH/CRITICAL stockout
rows.

## Report contents

`decision_report.html` / `decision_report.md`: synthetic-data disclaimer,
KPI summary with evidence IDs, category KPIs, promotion lift vs
cannibalization table, top leaking promotions + leakage by type, returns
pattern, stockout risk, recommendations (action / rationale / expected
effect / evidence IDs / confidence / DQ status), DQ gate results,
method-assumptions-limitations, and the lineage footer. A committed example
from the default seed-42 run is in
[`outputs/example/`](outputs/example/decision_report.md).

### Default run (seed 42) — exact observed output

| Measure | Value |
|---|---|
| Source events generated | 120,249 (70,568 basket lines; 29,790 transactions; 103,157 units) |
| Period / scope | 2025-01-06 → 2025-04-05 · 12 stores · 120 SKUs · 60 promotions |
| Charged sales / margin | 1,299,597.64 / 367,448.47 (28.3%) — synthetic currency units |
| Detected leakage | 2,640.12 = 0.202% of expected sales (stacking 801.92 · price mismatch 1,630.68 · returns excess 207.52) |
| Overcharges (separate) | 328.33 |
| DQ gates | 11/11 PASS |
| Recommendations | 9, each with evidence IDs + confidence + DQ status |

These numbers describe the synthetic generator's injected patterns being
detected — they are a correctness check, not a business result.

## How to run

```bash
# Full pipeline (generates ~120k synthetic events, builds SQLite DB + reports)
PYTHONPATH=src python -m retail_report_factory.cli run --output-dir outputs/run

# Smaller/faster run
PYTHONPATH=src python -m retail_report_factory.cli run \
  --output-dir outputs/small --days 35 --stores 4 --products 32 \
  --baskets-per-store-day 12

# Tests (25 unit + end-to-end, stdlib unittest)
PYTHONPATH=src python -m unittest discover -s tests -v

# Regenerate the small committed sample CSVs
PYTHONPATH=src python -m retail_report_factory.cli generate-sample --output-dir data/samples

# Docker (runs tests at build, pipeline as CMD)
docker build -t retail-report-factory . && docker run --rm retail-report-factory
```

Outputs per run: `retail_report_factory.db` (all layers + metadata),
`decision_report.html`, `decision_report.md`, `kpi_summary.json`.
Same seed + config ⇒ identical data and report (timestamps aside).

## Project layout

```
src/retail_report_factory/
  generator.py        deterministic synthetic events + injected patterns
  contracts.py        data contracts, schema-drift policy, quarantine
  ingestion.py        contract validation + bronze landing, CSV loading
  transformations.py  medallion build, SCD2, DQ gates, lineage
  analytics.py        lift/cannibalization, leakage, stockout, evidence, recs
  report.py           HTML + Markdown Decision Report
  cli.py              pipeline orchestration + CLI
sql/                  bronze/silver/gold reference models; gold_marts.sql is
                      executed; dbt-style model labelled not executed
examples/             Airflow / Kafka / PySpark sketches — NOT executed
data/samples/         small committed synthetic CSV excerpts
outputs/example/      committed example report from the default run
tests/                25 unittest tests (generator, contracts, analytics, e2e)
Dockerfile, .github/workflows/ci.yml, requirements.txt (dependency-free)
```

## Limitations

- **Synthetic data only.** Injected patterns being detected validates the
  pipeline logic; it says nothing about any real retailer. Demand,
  elasticity and leakage rates are invented parameters, documented in
  `generator.py`.
- **Observational lift.** 14-day pre-period baseline, no control group, no
  seasonality/weekend/competitor/concurrent-promotion adjustment. Real
  decisions need controlled tests or credible quasi-experimental design.
- **Policy assumption.** "Stacking = leakage" holds only if loyalty
  discounts are truly not meant to stack on promotions; if stacking is
  intended, it is a pricing-policy question, not a loss.
- **Margin scope.** Excludes labour, overheads, shrink beyond returns
  excess, and basket halo effects; vendor funding credited at the stated
  percentage.
- **Scope simplifications.** Promotions apply to all stores; one promotion
  per SKU; substitutes defined by subcategory only; no price-elasticity
  estimation; batch only (streaming is a labelled sketch).
- **Scale.** SQLite at ~120k events runs in seconds; the PySpark sketch
  documents the migration path, but no distributed run is claimed.
- **Returns flags** are segment-level screening patterns for human review,
  never evidence against an individual.

## Resume bullets (truthful, synthetic-project scoped)

- Built an evidence-linked retail promotion analytics pipeline (Python
  stdlib + SQLite, zero dependencies) that generates ~120k deterministic
  synthetic events and detects promotion cannibalization, discount-stacking
  and price-mismatch margin leakage, concentrated returns, and stockout
  risk.
- Implemented medallion architecture (bronze/silver/gold) with SCD Type 2
  dimensions, point-in-time fact joins, data contracts with schema-drift
  handling and quarantine, 11 recorded data-quality gates, and full
  lineage/run metadata.
- Designed an "evidence registry" so every KPI and recommendation in the
  generated HTML/Markdown category-manager report traces to source tables,
  supporting-record counts, sample record IDs, confidence and DQ status —
  with observational (non-causal) lift methodology and limitations stated
  in the report itself.
- Covered the pipeline with 25 unit/end-to-end tests, Docker and GitHub
  Actions CI; documented Airflow/Kafka/PySpark/dbt scale-out sketches as
  reference-only.

## LinkedIn post draft

> Promotions usually get judged on one number: the promoted SKU's sales
> spike. But what if most of that spike was borrowed from full-price
> substitutes in the same subcategory? What if loyalty discounts are
> quietly stacking on top of the promo, the POS price file disagrees with
> the shelf edge, and the promoted SKU is out of stock where demand lands?
>
> I built a portfolio project to explore exactly that: a retail promotion
> cannibalization + margin-leakage detector, structured as an
> evidence-linked "Decision Report Factory."
>
> 🔹 Deterministic synthetic generator (~120k events: basket lines,
> promotions, inventory, competitor prices, returns) — no real retailer
> data, patterns injected on purpose so the detectors can be verified
> 🔹 Medallion pipeline in SQLite: bronze → silver (SCD2 dimensions) →
> gold facts + KPI marts, with data contracts, schema-drift handling,
> quarantine, and 11 data-quality gates
> 🔹 Promotion lift vs cannibalization (14-day baseline — observational,
> explicitly not causal), leakage detection by type, returns-pattern
> screening, stockout-risk scoring
> 🔹 The part I care about most: every KPI and recommendation in the
> generated category-manager report carries an evidence ID that resolves
> to source tables, supporting records, confidence, and DQ status. No
> orphan numbers.
> 🔹 Python standard library only, 25 tests, Docker + CI
>
> Honest limits, stated in the report itself: synthetic data, no control
> group, and a labelled policy assumption behind "stacking = leakage."
> Detecting injected patterns proves the pipeline logic — the real-world
> version would need controlled tests before acting on any of it.
>
> Happy to hear how others handle promotion incrementality measurement —
> holdouts, matched stores, or something else?
>
> #DataEngineering #AnalyticsEngineering #RetailAnalytics #Python #SQL

---

*Independent personal project. Not affiliated with any employer or retailer.
All data synthetic.*
