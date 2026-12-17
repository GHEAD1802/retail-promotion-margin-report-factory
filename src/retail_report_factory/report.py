"""Category-manager Decision Report generation (Markdown + HTML).

Design rule: no orphan numbers. Every KPI section names its evidence ID,
every recommendation carries evidence IDs + confidence + DQ status, and the
report ends with a lineage footer (run id, source counts, layer row counts,
DQ gate results) so a reader can trace any figure back to the tables and
supporting records that produced it.
"""
from __future__ import annotations

import html
from pathlib import Path

DISCLAIMER = (
    "SYNTHETIC DATA — independent personal portfolio project. Every product, "
    "store, customer, price and event was invented by a deterministic "
    "generator; leakage and cannibalization patterns were deliberately "
    "injected so the detectors have something to find. Promotion lift is "
    "observational (pre-period baseline), not causal proof. Nothing here "
    "describes a real retailer or guarantees a real-world outcome."
)


def _fmt_money(x) -> str:
    return f"{float(x):,.2f}"


def _fmt_pct(x) -> str:
    return "n/a" if x is None else f"{float(x):,.1f}%"


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "/") for c in row) + " |")
    return "\n".join(out)


def render_markdown(ctx: dict) -> str:
    k = ctx["kpis"]
    lines: list[str] = []
    lines.append("# Retail Promotion & Margin-Leakage Decision Report")
    lines.append("")
    lines.append(f"> **{DISCLAIMER}**")
    lines.append("")
    lines.append(f"Run `{ctx['run_id']}` · Period {k['period_start']} to "
                 f"{k['period_end']} · Data-quality status: "
                 f"**{ctx['dq_status']}**")
    lines.append("")

    lines.append("## KPI summary")
    lines.append("")
    lines.append(_md_table(
        ["KPI", "Value", "Evidence"],
        [["Charged sales", _fmt_money(k["charged_sales"]), "EV-KPI-SALES"],
         ["Margin", f"{_fmt_money(k['margin_amount'])} ({k['margin_pct']:.1f}%)",
          "EV-KPI-MARGIN"],
         ["Detected margin leakage",
          f"{_fmt_money(k['leakage_total'])} ({k['leakage_rate_pct']:.3f}% of expected sales)",
          "EV-LEAK-TOTAL"],
         ["Promotion share of sales", _fmt_pct(k["promo_sales_share_pct"]),
          "EV-KPI-SALES"],
         ["Transactions / basket lines / units",
          f"{k['transactions']:,} / {k['basket_lines']:,} / {k['units_sold']:,}",
          "EV-KPI-SALES"],
         ["Average basket value", _fmt_money(k["avg_basket_value"]), "EV-KPI-SALES"],
         ["Returns", f"{k['returns_count']:,} ({k['returns_rate_pct']:.1f}% of lines), "
                     f"refunds {_fmt_money(k['returns_refund_total'])}",
          "EV-RETURNS-PATTERN"],
         ["Overcharges (tracked separately, never netted)",
          _fmt_money(k["overcharge_total"]), "EV-LEAK-TOTAL"],
         ["Competitor price index (avg competitor / base price)",
          str(k["competitor_price_index"]), "silver_competitor_prices"]]))
    lines.append("")

    lines.append("## Category KPIs")
    lines.append("")
    lines.append(_md_table(
        ["Category", "Units", "Charged sales", "Margin %", "Leakage", "Leakage rate %"],
        [[r["category"], f"{r['units']:,}", _fmt_money(r["charged_sales"]),
          _fmt_pct(r["margin_pct"]), _fmt_money(r["leakage_amount"]),
          f"{r['leakage_rate_pct']:.3f}%"] for r in ctx["category_kpis"]]))
    lines.append("")

    lines.append("## Promotion lift vs cannibalization")
    lines.append("")
    lines.append("Baseline method: units/day in the 14 days before each "
                 "promotion vs units/day during it; substitutes are the other "
                 "SKUs in the same subcategory. Cannibalization ratio = "
                 "substitute unit decline per day divided by promoted-SKU "
                 "unit gain per day. **Observational, not causal** — no "
                 "control group, no seasonality/weekend adjustment.")
    lines.append("")
    top_promos = sorted(ctx["promos"], key=lambda p: -abs(p["incremental_margin_estimate"]))[:12]
    lines.append(_md_table(
        ["Promo", "SKU", "Category", "Discount", "Lift", "Substitute change",
         "Cannibalization", "Incremental margin est.", "Confidence", "Evidence"],
        [[p["promo_id"], p["sku"], p["category"], _fmt_pct(p["discount_pct"] * 100),
          _fmt_pct(p["lift_pct"]), _fmt_pct(p["substitute_change_pct"]),
          f"{p['cannibalization_ratio']:.2f}",
          _fmt_money(p["incremental_margin_estimate"]), p["confidence"],
          p["evidence_id"]] for p in top_promos]))
    lines.append("")

    lines.append("## Top leaking promotions")
    lines.append("")
    lines.append("Leakage = charged below policy-expected price (loyalty must "
                 "not stack on a promotion), plus returns refund excess. "
                 "Overcharges are reported separately and never netted.")
    lines.append("")
    lines.append(_md_table(
        ["Promo", "SKU", "Category", "Leakage type", "Lines", "Leakage",
         "Leakage rate", "Evidence"],
        [[r["promo_id"], r["sku"], r["category"], r["leakage_type"],
          f"{r['line_count']:,}", _fmt_money(r["leakage_amount"]),
          f"{100 * r['leakage_rate']:.2f}%",
          "EV-LEAK-" + r["leakage_type"].upper()]
         for r in ctx["leaking_promos"][:12]]))
    lines.append("")
    bt = ctx["leakage"]["by_type"]
    lines.append(_md_table(
        ["Leakage type", "Records", "Amount", "Evidence"],
        [[name, f"{v['lines']:,}", _fmt_money(v["amount"]),
          "EV-LEAK-" + name.upper()] for name, v in sorted(bt.items())]))
    lines.append("")

    lines.append("## Returns pattern")
    lines.append("")
    ri = ctx["returns_info"]
    lines.append(f"{ri['flagged_customers']} of {ri['customers_total']:,} synthetic "
                 f"customers show concentrated returns (>=5 returns and >=15% "
                 f"of their lines), accounting for {ri['flagged_returns']:,} "
                 f"returns and {_fmt_money(ri['flagged_refund_excess'])} of "
                 "refund excess above price paid. Segment-level screening "
                 "signal only — not proof of abuse by any individual "
                 "(EV-RETURNS-PATTERN).")
    lines.append("")

    lines.append("## Stockout risk (top rows)")
    lines.append("")
    lines.append(_md_table(
        ["Store", "SKU", "Category", "On hand", "Avg daily units (14d)",
         "Days of cover", "Lead time", "Risk", "Evidence"],
        [[s["store_id"], s["sku"], s["category"], str(s["on_hand_units"]),
          f"{s['avg_daily_units_14d']:.2f}", f"{s['days_of_cover']:.1f}",
          f"{s['lead_time_days']}d", f"{s['risk_level']} ({s['risk_score']:.0f})",
          s["evidence_id"]] for s in ctx["stockouts"][:12]]))
    lines.append("")

    lines.append("## Recommendations")
    lines.append("")
    for rec in ctx["recommendations"]:
        lines.append(f"### {rec['recommendation_id']} [{rec['priority']}] {rec['title']}")
        lines.append("")
        lines.append(f"- **Action:** {rec['action']}")
        lines.append(f"- **Rationale:** {rec['rationale']}")
        lines.append(f"- **Expected effect:** {rec['expected_effect']}")
        lines.append(f"- **Evidence:** {', '.join(rec['evidence_ids'])}")
        lines.append(f"- **Confidence:** {rec['confidence']}")
        lines.append(f"- **Data-quality status:** {rec['dq_status']}")
        lines.append("")

    lines.append("## Data quality gates")
    lines.append("")
    lines.append(_md_table(
        ["Check", "Object", "Status", "Observed", "Threshold"],
        [[r["check_name"], r["object_name"], r["status"], r["observed"],
          r["threshold"]] for r in ctx["dq_results"]]))
    lines.append("")
    if ctx.get("drift_summary"):
        lines.append("Schema-drift events handled by data contracts: "
                     + "; ".join(f"{src}: {ev} x{n}"
                                 for src, events in ctx["drift_summary"].items()
                                 for ev, n in events.items()) + ".")
        lines.append("")

    lines.append("## Method, assumptions and limitations")
    lines.append("")
    lines.append("- Synthetic data only; injected patterns being detected "
                 "again is a pipeline check, not a real-world finding.")
    lines.append("- Lift/cannibalization use a 14-day pre-promotion baseline "
                 "with no control group and no seasonality, weekend, "
                 "competitor or concurrent-promotion adjustment: "
                 "observational screening signals, not causal proof.")
    lines.append("- Policy assumption: loyalty discounts must not stack on "
                 "promotions. If stacking is actually intended, 'stacking "
                 "leakage' is a pricing-policy question, not a loss.")
    lines.append("- Margin excludes labour, shrink beyond returns excess, "
                 "overheads and basket halo effects; vendor funding is "
                 "credited at the stated funding percentage.")
    lines.append("- Promotions apply to all stores; store-level promotion "
                 "variation and price elasticity estimation are out of scope.")
    lines.append("- Returns flags are segment-level screening patterns "
                 "requiring human review, never individual accusations.")
    lines.append("")

    lines.append("## Lineage footer")
    lines.append("")
    lines.append(f"- Run ID: `{ctx['run_id']}` (seed {ctx['seed']})")
    lines.append("- Source record counts: " + ", ".join(
        f"{name}={count:,}" for name, count in ctx["source_counts"].items()))
    lines.append("- Layer row counts: " + ", ".join(
        f"{name}={count:,}" for name, count in ctx["layer_counts"].items()))
    lines.append("- Lineage edges: " + "; ".join(
        f"{e['source_object']} -> {e['target_object']} ({e['row_count']:,})"
        for e in ctx["lineage"]))
    lines.append("- Evidence registry: every EV-* ID above resolves in the "
                 "`evidence_registry` table to its metric, source tables, "
                 "supporting-record count, sample record IDs, confidence "
                 "and DQ status.")
    lines.append("")
    return "\n".join(lines)


def _html_table(headers, rows) -> str:
    head = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row) + "</tr>"
        for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_html(ctx: dict) -> str:
    """Self-contained HTML rendering of the same evidence-linked report."""
    md = render_markdown(ctx)
    k = ctx["kpis"]
    rec_html = "".join(
        f"<section class='rec'><h3>{html.escape(r['recommendation_id'])} "
        f"[{html.escape(r['priority'])}] {html.escape(r['title'])}</h3>"
        f"<p><strong>Action:</strong> {html.escape(r['action'])}</p>"
        f"<p><strong>Rationale:</strong> {html.escape(r['rationale'])}</p>"
        f"<p><strong>Expected effect:</strong> {html.escape(r['expected_effect'])}</p>"
        f"<p class='meta'>Evidence: {html.escape(', '.join(r['evidence_ids']))} · "
        f"Confidence: {html.escape(r['confidence'])} · "
        f"DQ status: {html.escape(r['dq_status'])}</p></section>"
        for r in ctx["recommendations"])
    promo_rows = [[p["promo_id"], p["sku"], p["category"],
                   _fmt_pct(p["lift_pct"]), _fmt_pct(p["substitute_change_pct"]),
                   f"{p['cannibalization_ratio']:.2f}",
                   _fmt_money(p["incremental_margin_estimate"]),
                   p["confidence"], p["evidence_id"]]
                  for p in sorted(ctx["promos"],
                                  key=lambda p: -abs(p["incremental_margin_estimate"]))[:12]]
    leak_rows = [[r["promo_id"], r["sku"], r["category"], r["leakage_type"],
                  f"{r['line_count']:,}", _fmt_money(r["leakage_amount"]),
                  f"{100 * r['leakage_rate']:.2f}%"]
                 for r in ctx["leaking_promos"][:12]]
    stock_rows = [[s["store_id"], s["sku"], s["category"], s["on_hand_units"],
                   f"{s['days_of_cover']:.1f}", f"{s['lead_time_days']}d",
                   f"{s['risk_level']} ({s['risk_score']:.0f})", s["evidence_id"]]
                  for s in ctx["stockouts"][:12]]
    dq_rows = [[r["check_name"], r["object_name"], r["status"], r["observed"],
                r["threshold"]] for r in ctx["dq_results"]]
    lineage = "; ".join(
        f"{e['source_object']} -> {e['target_object']} ({e['row_count']:,})"
        for e in ctx["lineage"])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Retail Promotion &amp; Margin-Leakage Decision Report</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;margin:2rem auto;max-width:1080px;padding:0 1rem;color:#1a1a1a;line-height:1.5}}
table{{border-collapse:collapse;width:100%;margin:1rem 0;font-size:.9rem}}
th,td{{border:1px solid #ccc;padding:.4rem .6rem;text-align:left}}
th{{background:#f0f0f0}} .disclaimer{{background:#fff3cd;border:1px solid #e0c36a;padding:1rem;border-radius:6px}}
.rec{{border:1px solid #ddd;border-left:4px solid #2563eb;padding:.8rem 1rem;margin:1rem 0;border-radius:4px}}
.meta{{color:#555;font-size:.85rem}} footer{{border-top:2px solid #ddd;margin-top:2rem;padding-top:1rem;font-size:.85rem;color:#444}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1rem}}
.kpi{{border:1px solid #ddd;border-radius:6px;padding:1rem}} .kpi b{{font-size:1.3rem;display:block}}
</style></head><body>
<h1>Retail Promotion &amp; Margin-Leakage Decision Report</h1>
<p class="disclaimer"><strong>{html.escape(DISCLAIMER)}</strong></p>
<p>Run <code>{html.escape(ctx['run_id'])}</code> · Period {k['period_start']} to
{k['period_end']} · Data-quality status: <strong>{html.escape(ctx['dq_status'])}</strong></p>
<h2>KPI summary</h2>
<div class="kpis">
<div class="kpi">Charged sales<b>{_fmt_money(k['charged_sales'])}</b>EV-KPI-SALES</div>
<div class="kpi">Margin<b>{k['margin_pct']:.1f}%</b>EV-KPI-MARGIN</div>
<div class="kpi">Detected leakage<b>{_fmt_money(k['leakage_total'])}</b>EV-LEAK-TOTAL</div>
<div class="kpi">Promo share of sales<b>{k['promo_sales_share_pct']:.1f}%</b>EV-KPI-SALES</div>
<div class="kpi">Returns rate<b>{k['returns_rate_pct']:.1f}%</b>EV-RETURNS-PATTERN</div>
<div class="kpi">Avg basket<b>{_fmt_money(k['avg_basket_value'])}</b>EV-KPI-SALES</div>
</div>
<h2>Category KPIs</h2>
{_html_table(["Category","Units","Charged sales","Margin %","Leakage","Leakage rate %"],
             [[r["category"], f"{r['units']:,}", _fmt_money(r["charged_sales"]),
               _fmt_pct(r["margin_pct"]), _fmt_money(r["leakage_amount"]),
               f"{r['leakage_rate_pct']:.3f}%"] for r in ctx["category_kpis"]])}
<h2>Promotion lift vs cannibalization</h2>
<p>14-day pre-promotion baseline; substitutes = other SKUs in the same
subcategory. <strong>Observational, not causal.</strong></p>
{_html_table(["Promo","SKU","Category","Lift","Substitute change","Cannibalization","Incremental margin est.","Confidence","Evidence"], promo_rows)}
<h2>Top leaking promotions</h2>
{_html_table(["Promo","SKU","Category","Leakage type","Lines","Leakage","Leakage rate"], leak_rows)}
<h2>Returns pattern</h2>
<p>{ctx['returns_info']['flagged_customers']} of
{ctx['returns_info']['customers_total']:,} synthetic customers show concentrated
returns (&gt;=5 returns and &gt;=15% of their lines), accounting for
{ctx['returns_info']['flagged_returns']:,} returns and
{_fmt_money(ctx['returns_info']['flagged_refund_excess'])} of refund excess above
price paid. Segment-level screening signal only — not proof of abuse by any
individual (EV-RETURNS-PATTERN).</p>
<h2>Stockout risk (top rows)</h2>
{_html_table(["Store","SKU","Category","On hand","Days of cover","Lead time","Risk","Evidence"], stock_rows)}
<h2>Recommendations</h2>
{rec_html}
<h2>Data quality gates</h2>
{_html_table(["Check","Object","Status","Observed","Threshold"], dq_rows)}
<h2>Method, assumptions and limitations</h2>
<ul>
<li>Synthetic data only; detecting injected patterns is a pipeline check, not a real-world finding.</li>
<li>Lift/cannibalization: 14-day pre-period baseline, no control group, no seasonality adjustment — observational, not causal proof.</li>
<li>Policy assumption: loyalty discounts must not stack on promotions.</li>
<li>Margin excludes labour, overheads and basket halo effects; vendor funding credited at stated percentage.</li>
<li>Returns flags are segment-level screening patterns requiring human review.</li>
</ul>
<footer><h2>Lineage footer</h2>
<p>Run ID: <code>{html.escape(ctx['run_id'])}</code> (seed {ctx['seed']})</p>
<p>Source counts: {html.escape(', '.join(f"{n}={c:,}" for n, c in ctx['source_counts'].items()))}</p>
<p>Layer counts: {html.escape(', '.join(f"{n}={c:,}" for n, c in ctx['layer_counts'].items()))}</p>
<p>Lineage edges: {html.escape(lineage)}</p>
<p>Every EV-* ID resolves in the <code>evidence_registry</code> table to its
metric, source tables, supporting-record count, sample record IDs, confidence
and DQ status. Full Markdown twin of this report: decision_report.md
({len(md):,} characters).</p></footer>
</body></html>
"""


def write_reports(output_dir: str | Path, ctx: dict) -> dict[str, str]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    md_path = output_dir / "decision_report.md"
    html_path = output_dir / "decision_report.html"
    md_path.write_text(render_markdown(ctx))
    html_path.write_text(render_html(ctx))
    return {"markdown": str(md_path), "html": str(html_path)}
