"""Scoring and analytics: promo lift vs cannibalization, margin leakage,
stockout risk, returns patterns, and evidence-linked recommendations.

METHOD AND ITS LIMITS (also stated in every generated report):
Promotion "lift" here is OBSERVATIONAL, not causal. The baseline is the
14 days immediately before each promotion for the same SKU / substitutes /
category across all stores. There is no randomised control group, no
matching, and no adjustment for seasonality, weekend mix, competitor
activity, or concurrent promotions in other subcategories. On synthetic
data the injected demand shift will show up; on real data these numbers
would be a screening signal for a category manager to investigate, not
proof that a promotion caused anything. Confidence labels reflect sample
size, baseline length and data-quality status only -- never causal strength.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

BASELINE_DAYS = 14


# ---- pure scoring functions (unit-tested directly) -------------------------

def lift_pct(baseline_per_day: float, promo_per_day: float) -> float | None:
    if baseline_per_day <= 0:
        return None
    return round(100.0 * (promo_per_day - baseline_per_day) / baseline_per_day, 2)


def cannibalization_ratio(promoted_gain_per_day: float,
                          substitute_change_per_day: float) -> float:
    """Share of the promoted SKU's unit gain offset by substitute decline.

    0 = substitutes unaffected; 1 = every gained unit came from substitutes;
    >1 = substitutes lost more than the promoted SKU gained. Negative
    substitute change means decline. Returns 0 when there is no gain to
    attribute (ratio would be meaningless).
    """
    if promoted_gain_per_day <= 0:
        return 0.0
    decline = max(-substitute_change_per_day, 0.0)
    return round(decline / promoted_gain_per_day, 4) + 0.0  # normalise -0.0


def leakage_rate(leakage_amount: float, expected_sales: float) -> float:
    if expected_sales <= 0:
        return 0.0
    return round(leakage_amount / expected_sales, 6)


def stockout_risk(days_of_cover: float, lead_time_days: int) -> tuple[str, float]:
    """Risk level + 0-100 score from days of cover vs replenishment lead time."""
    if days_of_cover <= 0:
        return "CRITICAL", 100.0
    ratio = days_of_cover / max(lead_time_days, 1)
    if ratio < 0.5:
        level = "CRITICAL"
    elif ratio < 1.0:
        level = "HIGH"
    elif ratio < 2.0:
        level = "MEDIUM"
    else:
        level = "LOW"
    score = round(max(0.0, min(100.0, 100.0 * (1 - ratio / 3.0))), 1)
    return level, score


def confidence_label(supporting_records: int, baseline_days: int,
                     dq_passed: bool) -> str:
    """Confidence from evidence volume + baseline length + DQ status.

    Deliberately capped: observational synthetic analysis never earns
    'high causal confidence', so the top label is 'Medium-High (observational)'.
    """
    if not dq_passed or supporting_records < 30 or baseline_days < 7:
        return "Low"
    if supporting_records >= 300 and baseline_days >= BASELINE_DAYS:
        return "Medium-High (observational)"
    if supporting_records >= 100:
        return "Medium (observational)"
    return "Low-Medium (observational)"


# ---- evidence registry ------------------------------------------------------

def register_evidence(conn, run_id, evidence_id, metric_name, metric_value,
                      unit, source_objects, supporting_record_count,
                      sample_record_ids, dq_status, confidence, method_note):
    conn.execute(
        "INSERT OR REPLACE INTO evidence_registry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (evidence_id, run_id, metric_name, metric_value, unit, source_objects,
         int(supporting_record_count),
         json.dumps(list(sample_record_ids)[:5]), dq_status, confidence,
         method_note))


# ---- promotion performance --------------------------------------------------

def _units_between(conn, where: str, params: tuple, start: str, end: str) -> tuple[float, int]:
    row = conn.execute(
        f"SELECT COALESCE(SUM(quantity),0), COUNT(*) FROM gold_fact_basket_line"
        f" WHERE {where} AND sale_date BETWEEN ? AND ?",
        params + (start, end)).fetchone()
    return float(row[0]), int(row[1])


def compute_promo_performance(conn: sqlite3.Connection, run_id: str,
                              dq_status: str, dq_passed: bool) -> list[dict]:
    data_start = conn.execute(
        "SELECT MIN(sale_date) FROM gold_fact_basket_line").fetchone()[0]
    promos = conn.execute(
        "SELECT * FROM silver_promotions ORDER BY promo_id").fetchall()
    results: list[dict] = []
    for promo in promos:
        start = date.fromisoformat(promo["start_date"])
        end = date.fromisoformat(promo["end_date"])
        promo_days = (end - start).days + 1
        base_end = start - timedelta(days=1)
        base_start = max(date.fromisoformat(data_start),
                         start - timedelta(days=BASELINE_DAYS))
        baseline_days = max((base_end - base_start).days + 1, 0)
        if baseline_days == 0:
            continue
        sku, cat, sub = promo["sku"], promo["category"], promo["subcategory"]

        promo_units, promo_lines = _units_between(
            conn, "sku = ?", (sku,), promo["start_date"], promo["end_date"])
        base_units, _ = _units_between(
            conn, "sku = ?", (sku,), base_start.isoformat(), base_end.isoformat())
        sub_promo_units, _ = _units_between(
            conn, "category = ? AND subcategory = ? AND sku <> ?",
            (cat, sub, sku), promo["start_date"], promo["end_date"])
        sub_base_units, _ = _units_between(
            conn, "category = ? AND subcategory = ? AND sku <> ?",
            (cat, sub, sku), base_start.isoformat(), base_end.isoformat())
        cat_promo_units, _ = _units_between(
            conn, "category = ?", (cat,), promo["start_date"], promo["end_date"])
        cat_base_units, _ = _units_between(
            conn, "category = ?", (cat,), base_start.isoformat(), base_end.isoformat())

        promoted_pd = promo_units / promo_days
        baseline_pd = base_units / baseline_days
        sub_pd = sub_promo_units / promo_days
        sub_base_pd = sub_base_units / baseline_days
        cat_pd = cat_promo_units / promo_days
        cat_base_pd = cat_base_units / baseline_days

        money = conn.execute(
            "SELECT COALESCE(SUM(charged_sales),0), COALESCE(SUM(margin_amount),0),"
            " COALESCE(SUM(leakage_amount),0), COALESCE(SUM(expected_sales),0),"
            " COALESCE(SUM((base_unit_price - expected_unit_price) * quantity),0)"
            " FROM gold_fact_basket_line WHERE promo_id = ?",
            (promo["promo_id"],)).fetchone()
        charged_sales, promo_margin, leakage, expected_sales, discount_amount = (
            float(money[0]), float(money[1]), float(money[2]),
            float(money[3]), float(money[4]))
        base_margin = conn.execute(
            "SELECT COALESCE(SUM(margin_amount),0) FROM gold_fact_basket_line"
            " WHERE sku = ? AND sale_date BETWEEN ? AND ?",
            (sku, base_start.isoformat(), base_end.isoformat())).fetchone()[0]
        baseline_margin_pd = float(base_margin) / baseline_days
        # Vendor funding reimburses part of the discount; credit it back.
        funding_credit = discount_amount * float(promo["vendor_funding_pct"])
        incremental_margin = (promo_margin + funding_credit
                              - baseline_margin_pd * promo_days)

        ratio = cannibalization_ratio(promoted_pd - baseline_pd, sub_pd - sub_base_pd)
        confidence = confidence_label(promo_lines, baseline_days, dq_passed)
        evidence_id = f"EV-{promo['promo_id']}"
        sample_ids = [r[0] for r in conn.execute(
            "SELECT line_id FROM gold_fact_basket_line WHERE promo_id = ?"
            " ORDER BY line_id LIMIT 5", (promo["promo_id"],)).fetchall()]

        record = {
            "promo_id": promo["promo_id"], "sku": sku, "category": cat,
            "subcategory": sub, "start_date": promo["start_date"],
            "end_date": promo["end_date"], "discount_pct": promo["discount_pct"],
            "promo_days": promo_days, "baseline_days": baseline_days,
            "promoted_units_per_day": round(promoted_pd, 2),
            "baseline_units_per_day": round(baseline_pd, 2),
            "lift_pct": lift_pct(baseline_pd, promoted_pd),
            "substitute_units_per_day": round(sub_pd, 2),
            "substitute_baseline_per_day": round(sub_base_pd, 2),
            "substitute_change_pct": lift_pct(sub_base_pd, sub_pd),
            "cannibalization_ratio": ratio,
            "category_units_per_day": round(cat_pd, 2),
            "category_baseline_per_day": round(cat_base_pd, 2),
            "incremental_category_units": round((cat_pd - cat_base_pd) * promo_days, 1),
            "promo_charged_sales": round(charged_sales, 2),
            "promo_margin": round(promo_margin, 2),
            "baseline_margin_per_day": round(baseline_margin_pd, 2),
            "incremental_margin_estimate": round(incremental_margin, 2),
            "leakage_amount": round(leakage, 2),
            "leakage_rate": leakage_rate(leakage, expected_sales),
            "confidence": confidence, "evidence_id": evidence_id,
        }
        conn.execute(
            "INSERT INTO gold_promo_performance VALUES"
            f" ({', '.join('?' * len(record))})", tuple(record.values()))
        register_evidence(
            conn, run_id, evidence_id,
            f"Cannibalization ratio for {promo['promo_id']} ({sku})",
            ratio, "ratio",
            "gold_fact_basket_line, silver_promotions", promo_lines, sample_ids,
            dq_status, confidence,
            f"Observational: {promo_days}d promo window vs {baseline_days}d "
            "pre-promo baseline; substitutes = same subcategory, other SKUs. "
            "Not causal proof.")
        results.append(record)
    conn.commit()
    return results


# ---- margin leakage ----------------------------------------------------------

def compute_leakage(conn: sqlite3.Connection, run_id: str, dq_status: str) -> dict:
    # Leakage rate denominator is ALL expected sales for that promo/SKU,
    # not just the leaking lines (which would inflate the rate ~50x).
    conn.execute("""
        INSERT INTO gold_margin_leakage_by_promo
        WITH totals AS (
            SELECT promo_id, sku, SUM(expected_sales) AS total_expected,
                   SUM(charged_sales) AS total_charged
            FROM gold_fact_basket_line GROUP BY promo_id, sku)
        SELECT COALESCE(NULLIF(f.promo_id,''),'(no promotion)'), f.sku,
               f.category, f.leakage_type, COUNT(*),
               ROUND(SUM(f.leakage_amount),2), ROUND(t.total_charged,2),
               ROUND(SUM(f.leakage_amount) / NULLIF(t.total_expected,0), 6)
        FROM gold_fact_basket_line f
        JOIN totals t ON t.promo_id = f.promo_id AND t.sku = f.sku
        WHERE f.leakage_amount > 0
        GROUP BY f.promo_id, f.sku, f.category, f.leakage_type
    """)
    by_type = {r[0]: {"lines": r[1], "amount": round(float(r[2]), 2)}
               for r in conn.execute(
                   "SELECT leakage_type, COUNT(*), SUM(leakage_amount)"
                   " FROM gold_fact_basket_line WHERE leakage_amount > 0"
                   " GROUP BY leakage_type").fetchall()}
    returns_row = conn.execute(
        "SELECT SUM(CASE WHEN refund_excess_leakage > 0 THEN 1 ELSE 0 END),"
        " COALESCE(SUM(refund_excess_leakage),0),"
        " COALESCE(SUM(refund_amount),0) FROM gold_fact_returns").fetchone()
    returns_leakage = round(float(returns_row[1]), 2)
    by_type["returns_refund_excess"] = {
        "lines": int(returns_row[0] or 0), "amount": returns_leakage}
    total = round(sum(v["amount"] for v in by_type.values()), 2)

    for key, label in [("discount_stacking", "Discount-stacking leakage"),
                       ("price_mismatch_undercharge", "Price-mismatch undercharge leakage"),
                       ("returns_refund_excess", "Returns refund-excess leakage")]:
        entry = by_type.get(key, {"lines": 0, "amount": 0.0})
        sample = []
        if key == "returns_refund_excess":
            sample = [r[0] for r in conn.execute(
                "SELECT return_id FROM gold_fact_returns"
                " WHERE refund_excess_leakage > 0 ORDER BY return_id LIMIT 5")]
            sources = "gold_fact_returns"
        else:
            sample = [r[0] for r in conn.execute(
                "SELECT line_id FROM gold_fact_basket_line"
                " WHERE leakage_type = ? ORDER BY line_id LIMIT 5", (key,))]
            sources = "gold_fact_basket_line"
        register_evidence(
            conn, run_id, f"EV-LEAK-{key.upper()}", label, entry["amount"],
            "currency units (synthetic)", sources, entry["lines"], sample,
            dq_status, "Medium (observational)",
            "Policy assumption: loyalty discounts must not stack on promotions; "
            "charged below policy-expected price is leakage. Overcharges are "
            "tracked separately and never netted.")
    register_evidence(
        conn, run_id, "EV-LEAK-TOTAL", "Total detected margin leakage", total,
        "currency units (synthetic)",
        "gold_fact_basket_line, gold_fact_returns",
        sum(v["lines"] for v in by_type.values()), [], dq_status,
        "Medium (observational)",
        "Sum of stacking + price-mismatch undercharge + returns refund excess.")
    conn.commit()
    return {"by_type": by_type, "total": total,
            "returns_refund_total": round(float(returns_row[2]), 2)}


def returns_pattern(conn: sqlite3.Connection, run_id: str, dq_status: str) -> dict:
    """Concentrated-returns pattern at segment level (synthetic customers).

    Flags customers whose return count is an outlier vs their purchase count.
    Reported as an aggregate segment for policy review -- on real data this
    would need human review and must never be treated as proof of abuse by
    any individual.
    """
    rows = conn.execute("""
        SELECT c.customer_id, c.purchase_lines, COALESCE(r.return_count,0),
               COALESCE(r.refund_excess,0)
        FROM (SELECT customer_id, COUNT(*) AS purchase_lines
              FROM gold_fact_basket_line GROUP BY customer_id) c
        LEFT JOIN (SELECT customer_id, COUNT(*) AS return_count,
                          SUM(refund_excess_leakage) AS refund_excess
                   FROM gold_fact_returns GROUP BY customer_id) r
          ON r.customer_id = c.customer_id
    """).fetchall()
    flagged = [r for r in rows
               if r[2] >= 5 and r[1] > 0 and (r[2] / r[1]) >= 0.15]
    flagged.sort(key=lambda r: -r[2])
    summary = {
        "customers_total": len(rows),
        "flagged_customers": len(flagged),
        "flagged_returns": int(sum(r[2] for r in flagged)),
        "flagged_refund_excess": round(float(sum(r[3] for r in flagged)), 2),
        "top_flagged": [{"customer_id": r[0], "purchase_lines": r[1],
                         "returns": r[2],
                         "return_rate_pct": round(100 * r[2] / r[1], 1)}
                        for r in flagged[:5]],
    }
    register_evidence(
        conn, run_id, "EV-RETURNS-PATTERN",
        "Customers with concentrated returns (>=5 returns, >=15% of lines)",
        summary["flagged_customers"], "synthetic customers",
        "gold_fact_basket_line, gold_fact_returns",
        summary["flagged_returns"],
        [t["customer_id"] for t in summary["top_flagged"]], dq_status,
        "Low-Medium (observational)",
        "Segment-level screening pattern only; not proof of abuse by any "
        "individual. Human review required before any action.")
    conn.commit()
    return summary


# ---- stockout risk -----------------------------------------------------------

def compute_stockout_risk(conn: sqlite3.Connection, run_id: str,
                          dq_status: str, top_n: int = 25) -> list[dict]:
    latest = conn.execute(
        "SELECT MAX(snapshot_date) FROM silver_inventory_snapshots").fetchone()[0]
    max_sale = conn.execute(
        "SELECT MAX(sale_date) FROM gold_fact_basket_line").fetchone()[0]
    window_start = (date.fromisoformat(max_sale) - timedelta(days=13)).isoformat()
    rows = conn.execute("""
        SELECT i.store_id, i.sku, p.category, i.snapshot_date, i.on_hand_units,
               i.lead_time_days,
               COALESCE(v.units_14d, 0) / 14.0 AS avg_daily
        FROM silver_inventory_snapshots i
        JOIN dim_product_scd2 p ON p.sku = i.sku AND p.is_current = 1
        LEFT JOIN (SELECT store_id, sku, SUM(quantity) AS units_14d
                   FROM gold_fact_basket_line WHERE sale_date >= ?
                   GROUP BY store_id, sku) v
          ON v.store_id = i.store_id AND v.sku = i.sku
        WHERE i.snapshot_date = ?
    """, (window_start, latest)).fetchall()
    scored = []
    for r in rows:
        avg_daily = float(r[6])
        if avg_daily <= 0:
            continue  # no recent demand: cover is effectively infinite
        cover = float(r[4]) / avg_daily
        level, score = stockout_risk(cover, int(r[5]))
        scored.append({
            "store_id": r[0], "sku": r[1], "category": r[2],
            "snapshot_date": r[3], "on_hand_units": int(r[4]),
            "avg_daily_units_14d": round(avg_daily, 3),
            "days_of_cover": round(cover, 2), "lead_time_days": int(r[5]),
            "risk_level": level, "risk_score": score,
            "evidence_id": f"EV-STOCK-{r[0]}-{r[1]}",
        })
    scored.sort(key=lambda x: -x["risk_score"])
    top = scored[:top_n]
    for rec in top:
        conn.execute(
            "INSERT INTO gold_stockout_risk VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            tuple(rec.values()))
        register_evidence(
            conn, run_id, rec["evidence_id"],
            f"Stockout risk {rec['store_id']} / {rec['sku']}",
            rec["days_of_cover"], "days of cover",
            "silver_inventory_snapshots, gold_fact_basket_line", 1,
            [f"{rec['store_id']}:{rec['sku']}@{rec['snapshot_date']}"],
            dq_status, "Medium (observational)",
            "Latest on-hand divided by trailing-14-day average daily units "
            "for that store/SKU, compared with replenishment lead time.")
    conn.commit()
    return top


# ---- KPI summary --------------------------------------------------------------

def kpi_summary(conn: sqlite3.Connection, run_id: str, dq_status: str,
                leakage_total: float) -> dict:
    row = conn.execute("""
        SELECT COUNT(*), COUNT(DISTINCT transaction_id), SUM(quantity),
               SUM(charged_sales), SUM(expected_sales), SUM(margin_amount),
               SUM(CASE WHEN promo_id <> '' THEN charged_sales ELSE 0 END),
               MIN(sale_date), MAX(sale_date), SUM(overcharge_amount)
        FROM gold_fact_basket_line""").fetchone()
    lines, txns, units = int(row[0]), int(row[1]), int(row[2])
    charged, expected, margin = float(row[3]), float(row[4]), float(row[5])
    promo_sales = float(row[6])
    returns = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(refund_amount),0) FROM gold_fact_returns"
    ).fetchone()
    comp = conn.execute("""
        SELECT ROUND(AVG(c.competitor_unit_price / p.base_price), 4)
        FROM silver_competitor_prices c
        JOIN dim_product_scd2 p ON p.sku = c.sku AND p.is_current = 1
    """).fetchone()[0]
    kpis = {
        "period_start": row[7], "period_end": row[8],
        "basket_lines": lines, "transactions": txns, "units_sold": units,
        "charged_sales": round(charged, 2),
        "expected_sales": round(expected, 2),
        "margin_amount": round(margin, 2),
        "margin_pct": round(100 * margin / charged, 2) if charged else 0.0,
        "promo_sales_share_pct": round(100 * promo_sales / charged, 2) if charged else 0.0,
        "avg_basket_value": round(charged / txns, 2) if txns else 0.0,
        "leakage_total": leakage_total,
        "leakage_rate_pct": round(100 * leakage_total / expected, 3) if expected else 0.0,
        "overcharge_total": round(float(row[9]), 2),
        "returns_count": int(returns[0]),
        "returns_refund_total": round(float(returns[1]), 2),
        "returns_rate_pct": round(100 * int(returns[0]) / lines, 2) if lines else 0.0,
        "competitor_price_index": comp,
    }
    register_evidence(
        conn, run_id, "EV-KPI-SALES", "Total charged sales (synthetic)",
        kpis["charged_sales"], "currency units (synthetic)",
        "gold_fact_basket_line", lines, [], dq_status,
        "Medium-High (observational)",
        "Sum of charged_unit_price * quantity over all gold fact lines.")
    register_evidence(
        conn, run_id, "EV-KPI-MARGIN", "Margin % of charged sales",
        kpis["margin_pct"], "percent", "gold_fact_basket_line", lines, [],
        dq_status, "Medium-High (observational)",
        "(charged - unit_cost) * quantity, before vendor funding credits, "
        "shrink, labour and overheads.")
    conn.commit()
    return kpis


# ---- recommendations -----------------------------------------------------------

def build_recommendations(conn: sqlite3.Connection, run_id: str,
                          dq_status: str, promos: list[dict],
                          leakage: dict, stockouts: list[dict],
                          returns_info: dict) -> list[dict]:
    recs: list[dict] = []

    def add(priority, category, title, action, rationale, evidence_ids,
            confidence, expected_effect):
        recs.append({
            "recommendation_id": f"REC-{len(recs) + 1:03d}",
            "priority": priority, "category": category, "title": title,
            "action": action, "rationale": rationale,
            "evidence_ids": evidence_ids, "confidence": confidence,
            "dq_status": dq_status, "expected_effect": expected_effect,
        })

    # High cannibalization + non-positive incremental margin: promo mostly
    # shuffles units between substitutes at a discount.
    weak = sorted([p for p in promos
                   if p["cannibalization_ratio"] >= 0.6
                   and p["incremental_margin_estimate"] <= 0],
                  key=lambda p: p["incremental_margin_estimate"])
    for p in weak[:3]:
        add("High", p["category"],
            f"Rework or drop {p['promo_id']} on {p['sku']} ({p['subcategory']})",
            "Reduce discount depth, bundle with a complementary subcategory, "
            "or reallocate funding to a SKU with lower substitute overlap; "
            "validate with a controlled test before scaling.",
            f"Lift {p['lift_pct']}% but cannibalization ratio "
            f"{p['cannibalization_ratio']:.2f} and incremental margin estimate "
            f"{p['incremental_margin_estimate']:,.2f} (observational baseline "
            "method; not causal proof).",
            [p["evidence_id"], "EV-KPI-MARGIN"], p["confidence"],
            "Avoid discounting units that would likely have sold as substitutes.")

    strong = sorted([p for p in promos
                     if p["cannibalization_ratio"] < 0.35
                     and p["incremental_margin_estimate"] > 0],
                    key=lambda p: -p["incremental_margin_estimate"])
    for p in strong[:2]:
        add("Medium", p["category"],
            f"Consider repeating {p['promo_id']} pattern on {p['sku']}",
            "Repeat with similar depth/mechanics in a comparable window and "
            "measure against a holdout or matched stores next time.",
            f"Lift {p['lift_pct']}%, cannibalization ratio "
            f"{p['cannibalization_ratio']:.2f}, incremental margin estimate "
            f"{p['incremental_margin_estimate']:,.2f} (observational).",
            [p["evidence_id"]], p["confidence"],
            "Candidate for incremental category margin if the pattern holds "
            "under controlled measurement.")

    stacking = leakage["by_type"].get("discount_stacking", {"amount": 0, "lines": 0})
    if stacking["amount"] > 0:
        add("High", "All categories",
            "Enforce no-stacking rule at POS / promotion engine",
            "Block loyalty/coupon discounts on promoted lines (or explicitly "
            "approve stacking in the promotion setup so expected price "
            "reflects it), then re-run this detector to confirm leakage falls.",
            f"{stacking['lines']:,} promoted lines stacked a loyalty discount, "
            f"leaking {stacking['amount']:,.2f} vs policy-expected price.",
            ["EV-LEAK-DISCOUNT_STACKING", "EV-LEAK-TOTAL"],
            "Medium (observational)",
            "Recovers stacking leakage if the policy assumption is correct; "
            "confirm policy intent first.")

    mismatch = leakage["by_type"].get("price_mismatch_undercharge",
                                      {"amount": 0, "lines": 0})
    if mismatch["amount"] > 0:
        add("High", "All categories",
            "Audit price-file / shelf-edge vs POS charged prices",
            "Reconcile the promotion price file to POS for the SKUs in the "
            "leaking-promotions table; check effective-date handling on "
            "promotion start/end days.",
            f"{mismatch['lines']:,} lines charged below policy-expected price "
            f"with no discount component explaining it "
            f"({mismatch['amount']:,.2f}). Overcharges are tracked separately.",
            ["EV-LEAK-PRICE_MISMATCH_UNDERCHARGE", "EV-LEAK-TOTAL"],
            "Medium (observational)",
            "Stops unexplained undercharging; also reduces overcharge risk "
            "to customers.")

    if returns_info["flagged_customers"] > 0:
        add("Medium", "All categories",
            "Review returns policy for the concentrated-returns segment",
            "Human-review the flagged segment pattern (receipt requirements, "
            "refund-to-original-tender, refund-at-price-paid enforcement). "
            "Do not act against individuals on this signal alone.",
            f"{returns_info['flagged_customers']} synthetic customers account "
            f"for {returns_info['flagged_returns']:,} returns with "
            f"{returns_info['flagged_refund_excess']:,.2f} refund excess "
            "above price paid.",
            ["EV-RETURNS-PATTERN", "EV-LEAK-RETURNS_REFUND_EXCESS"],
            "Low-Medium (observational)",
            "Reduces refund-excess leakage while protecting legitimate returns.")

    critical = [s for s in stockouts if s["risk_level"] in ("CRITICAL", "HIGH")]
    if critical:
        top = critical[:3]
        add("High", top[0]["category"],
            "Expedite replenishment for highest stockout-risk store/SKUs",
            "Prioritise replenishment / inter-store transfer for: "
            + "; ".join(f"{s['store_id']} {s['sku']} "
                        f"({s['days_of_cover']:.1f} days cover vs "
                        f"{s['lead_time_days']}d lead time)" for s in top) + ".",
            f"{len(critical)} of the top-{len(stockouts)} risk rows are "
            "HIGH/CRITICAL on latest snapshot vs trailing-14-day demand.",
            [s["evidence_id"] for s in top], "Medium (observational)",
            "Protects promoted-SKU availability; stockouts during a "
            "promotion waste the discount funding.")

    for rec in recs:
        conn.execute(
            "INSERT INTO gold_recommendations VALUES (?,?,?,?,?,?,?,?,?,?)",
            (rec["recommendation_id"], rec["priority"], rec["category"],
             rec["title"], rec["action"], rec["rationale"],
             json.dumps(rec["evidence_ids"]), rec["confidence"],
             rec["dq_status"], rec["expected_effect"]))
    conn.commit()
    return recs
