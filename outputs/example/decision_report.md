# Retail Promotion & Margin-Leakage Decision Report

> **SYNTHETIC DATA — independent personal portfolio project. Every product, store, customer, price and event was invented by a deterministic generator; leakage and cannibalization patterns were deliberately injected so the detectors have something to find. Promotion lift is observational (pre-period baseline), not causal proof. Nothing here describes a real retailer or guarantees a real-world outcome.**

Run `RUN-42-90d-12s-120p` · Period 2025-01-06 to 2025-04-05 · Data-quality status: **PASS (11/11 gates)**

## KPI summary

| KPI | Value | Evidence |
|---|---|---|
| Charged sales | 1,299,597.64 | EV-KPI-SALES |
| Margin | 367,448.47 (28.3%) | EV-KPI-MARGIN |
| Detected margin leakage | 2,640.12 (0.202% of expected sales) | EV-LEAK-TOTAL |
| Promotion share of sales | 10.3% | EV-KPI-SALES |
| Transactions / basket lines / units | 29,790 / 70,568 / 103,157 | EV-KPI-SALES |
| Average basket value | 43.63 | EV-KPI-SALES |
| Returns | 1,455 (2.1% of lines), refunds 18,729.10 | EV-RETURNS-PATTERN |
| Overcharges (tracked separately, never netted) | 328.33 | EV-LEAK-TOTAL |
| Competitor price index (avg competitor / base price) | 0.9936 | silver_competitor_prices |

## Category KPIs

| Category | Units | Charged sales | Margin % | Leakage | Leakage rate % |
|---|---|---|---|---|---|
| Frozen | 14,481 | 181,845.65 | 30.2% | 383.16 | 0.210% |
| Personal Care | 14,647 | 180,467.14 | 25.7% | 311.13 | 0.172% |
| Snacks | 13,170 | 178,112.58 | 27.9% | 335.05 | 0.187% |
| Pantry | 12,250 | 172,009.55 | 27.4% | 398.81 | 0.231% |
| Beverages | 13,240 | 169,625.92 | 31.0% | 296.42 | 0.174% |
| Dairy & Eggs | 11,806 | 163,587.55 | 26.7% | 303.03 | 0.184% |
| Household | 11,123 | 129,797.01 | 28.6% | 229.48 | 0.176% |
| Bakery | 12,440 | 124,152.24 | 28.8% | 175.52 | 0.141% |

## Promotion lift vs cannibalization

Baseline method: units/day in the 14 days before each promotion vs units/day during it; substitutes are the other SKUs in the same subcategory. Cannibalization ratio = substitute unit decline per day divided by promoted-SKU unit gain per day. **Observational, not causal** — no control group, no seasonality/weekend adjustment.

| Promo | SKU | Category | Discount | Lift | Substitute change | Cannibalization | Incremental margin est. | Confidence | Evidence |
|---|---|---|---|---|---|---|---|---|---|
| PROMO-009 | SKU-0041 | Pantry | 15.0% | 221.9% | -44.3% | 0.78 | 1,409.41 | Medium (observational) | EV-PROMO-009 |
| PROMO-060 | SKU-0013 | Frozen | 30.0% | 573.9% | -25.5% | 0.36 | 1,331.47 | Medium (observational) | EV-PROMO-060 |
| PROMO-046 | SKU-0076 | Snacks | 25.0% | 300.5% | -34.0% | 0.58 | 1,111.92 | Medium (observational) | EV-PROMO-046 |
| PROMO-038 | SKU-0037 | Frozen | 10.0% | 177.3% | 11.4% | 0.00 | 1,111.44 | Medium (observational) | EV-PROMO-038 |
| PROMO-049 | SKU-0061 | Frozen | 30.0% | 385.6% | -30.8% | 0.60 | 1,082.43 | Medium (observational) | EV-PROMO-049 |
| PROMO-055 | SKU-0012 | Snacks | 20.0% | 257.0% | -44.9% | 0.99 | 980.50 | Medium (observational) | EV-PROMO-055 |
| PROMO-053 | SKU-0089 | Pantry | 10.0% | 228.2% | -34.4% | 0.93 | 922.17 | Medium (observational) | EV-PROMO-053 |
| PROMO-052 | SKU-0083 | Beverages | 40.0% | 406.9% | -47.6% | 0.46 | 664.32 | Medium-High (observational) | EV-PROMO-052 |
| PROMO-008 | SKU-0080 | Bakery | 40.0% | 518.0% | -50.7% | 0.49 | 572.60 | Medium (observational) | EV-PROMO-008 |
| PROMO-003 | SKU-0047 | Personal Care | 15.0% | 203.4% | -11.1% | 0.33 | 518.83 | Medium (observational) | EV-PROMO-003 |
| PROMO-035 | SKU-0098 | Dairy & Eggs | 40.0% | 202.3% | -45.5% | 1.37 | 506.38 | Medium (observational) | EV-PROMO-035 |
| PROMO-002 | SKU-0026 | Dairy & Eggs | 10.0% | 125.5% | -43.3% | 1.67 | 485.74 | Medium (observational) | EV-PROMO-002 |

## Top leaking promotions

Leakage = charged below policy-expected price (loyalty must not stack on a promotion), plus returns refund excess. Overcharges are reported separately and never netted.

| Promo | SKU | Category | Leakage type | Lines | Leakage | Leakage rate | Evidence |
|---|---|---|---|---|---|---|---|
| PROMO-049 | SKU-0061 | Frozen | discount_stacking | 15 | 51.43 | 0.90% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-046 | SKU-0076 | Snacks | discount_stacking | 14 | 46.74 | 0.95% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-003 | SKU-0047 | Personal Care | discount_stacking | 10 | 45.59 | 1.03% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-055 | SKU-0012 | Snacks | discount_stacking | 6 | 35.08 | 0.44% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-034 | SKU-0101 | Frozen | discount_stacking | 7 | 34.81 | 1.08% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-055 | SKU-0012 | Snacks | price_mismatch_undercharge | 6 | 31.59 | 0.40% | EV-LEAK-PRICE_MISMATCH_UNDERCHARGE |
| PROMO-053 | SKU-0089 | Pantry | discount_stacking | 7 | 29.39 | 0.71% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-009 | SKU-0041 | Pantry | discount_stacking | 8 | 27.21 | 0.42% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-002 | SKU-0026 | Dairy & Eggs | discount_stacking | 9 | 26.22 | 1.22% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-038 | SKU-0037 | Frozen | discount_stacking | 12 | 25.15 | 0.63% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-050 | SKU-0022 | Household | discount_stacking | 9 | 24.00 | 0.38% | EV-LEAK-DISCOUNT_STACKING |
| PROMO-047 | SKU-0028 | Snacks | discount_stacking | 9 | 21.83 | 0.86% | EV-LEAK-DISCOUNT_STACKING |

| Leakage type | Records | Amount | Evidence |
|---|---|---|---|
| discount_stacking | 380 | 801.92 | EV-LEAK-DISCOUNT_STACKING |
| price_mismatch_undercharge | 690 | 1,630.68 | EV-LEAK-PRICE_MISMATCH_UNDERCHARGE |
| returns_refund_excess | 102 | 207.52 | EV-LEAK-RETURNS_REFUND_EXCESS |

## Returns pattern

12 of 800 synthetic customers show concentrated returns (>=5 returns and >=15% of their lines), accounting for 255 returns and 207.52 of refund excess above price paid. Segment-level screening signal only — not proof of abuse by any individual (EV-RETURNS-PATTERN).

## Stockout risk (top rows)

| Store | SKU | Category | On hand | Avg daily units (14d) | Days of cover | Lead time | Risk | Evidence |
|---|---|---|---|---|---|---|---|---|
| STORE-02 | SKU-0066 | Dairy & Eggs | 0 | 0.07 | 0.0 | 3d | CRITICAL (100) | EV-STOCK-STORE-02-SKU-0066 |
| STORE-03 | SKU-0076 | Snacks | 0 | 0.36 | 0.0 | 5d | CRITICAL (100) | EV-STOCK-STORE-03-SKU-0076 |
| STORE-07 | SKU-0102 | Household | 0 | 0.50 | 0.0 | 4d | CRITICAL (100) | EV-STOCK-STORE-07-SKU-0102 |
| STORE-09 | SKU-0092 | Snacks | 0 | 0.43 | 0.0 | 4d | CRITICAL (100) | EV-STOCK-STORE-09-SKU-0092 |
| STORE-09 | SKU-0107 | Beverages | 0 | 0.86 | 0.0 | 2d | CRITICAL (100) | EV-STOCK-STORE-09-SKU-0107 |
| STORE-10 | SKU-0109 | Frozen | 0 | 0.50 | 0.0 | 2d | CRITICAL (100) | EV-STOCK-STORE-10-SKU-0109 |
| STORE-06 | SKU-0112 | Bakery | 1 | 1.71 | 0.6 | 3d | CRITICAL (94) | EV-STOCK-STORE-06-SKU-0112 |
| STORE-02 | SKU-0063 | Personal Care | 1 | 0.86 | 1.2 | 5d | CRITICAL (92) | EV-STOCK-STORE-02-SKU-0063 |
| STORE-04 | SKU-0003 | Beverages | 1 | 1.07 | 0.9 | 4d | CRITICAL (92) | EV-STOCK-STORE-04-SKU-0003 |
| STORE-11 | SKU-0067 | Beverages | 3 | 1.71 | 1.8 | 5d | CRITICAL (88) | EV-STOCK-STORE-11-SKU-0067 |
| STORE-07 | SKU-0007 | Personal Care | 2 | 1.07 | 1.9 | 4d | CRITICAL (84) | EV-STOCK-STORE-07-SKU-0007 |
| STORE-08 | SKU-0009 | Pantry | 2 | 0.79 | 2.5 | 5d | HIGH (83) | EV-STOCK-STORE-08-SKU-0009 |

## Recommendations

### REC-001 [High] Rework or drop PROMO-050 on SKU-0022 (Laundry)

- **Action:** Reduce discount depth, bundle with a complementary subcategory, or reallocate funding to a SKU with lower substitute overlap; validate with a controlled test before scaling.
- **Rationale:** Lift 207.27% but cannibalization ratio 0.69 and incremental margin estimate -243.58 (observational baseline method; not causal proof).
- **Expected effect:** Avoid discounting units that would likely have sold as substitutes.
- **Evidence:** EV-PROMO-050, EV-KPI-MARGIN
- **Confidence:** Medium-High (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-002 [High] Rework or drop PROMO-012 on SKU-0016 (Pastries)

- **Action:** Reduce discount depth, bundle with a complementary subcategory, or reallocate funding to a SKU with lower substitute overlap; validate with a controlled test before scaling.
- **Rationale:** Lift 297.53% but cannibalization ratio 0.74 and incremental margin estimate -231.33 (observational baseline method; not causal proof).
- **Expected effect:** Avoid discounting units that would likely have sold as substitutes.
- **Evidence:** EV-PROMO-012, EV-KPI-MARGIN
- **Confidence:** Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-003 [High] Rework or drop PROMO-031 on SKU-0079 (Hair Care)

- **Action:** Reduce discount depth, bundle with a complementary subcategory, or reallocate funding to a SKU with lower substitute overlap; validate with a controlled test before scaling.
- **Rationale:** Lift 182.8% but cannibalization ratio 0.66 and incremental margin estimate -210.05 (observational baseline method; not causal proof).
- **Expected effect:** Avoid discounting units that would likely have sold as substitutes.
- **Evidence:** EV-PROMO-031, EV-KPI-MARGIN
- **Confidence:** Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-004 [Medium] Consider repeating PROMO-038 pattern on SKU-0037

- **Action:** Repeat with similar depth/mechanics in a comparable window and measure against a holdout or matched stores next time.
- **Rationale:** Lift 177.27%, cannibalization ratio 0.00, incremental margin estimate 1,111.44 (observational).
- **Expected effect:** Candidate for incremental category margin if the pattern holds under controlled measurement.
- **Evidence:** EV-PROMO-038
- **Confidence:** Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-005 [Medium] Consider repeating PROMO-003 pattern on SKU-0047

- **Action:** Repeat with similar depth/mechanics in a comparable window and measure against a holdout or matched stores next time.
- **Rationale:** Lift 203.41%, cannibalization ratio 0.33, incremental margin estimate 518.83 (observational).
- **Expected effect:** Candidate for incremental category margin if the pattern holds under controlled measurement.
- **Evidence:** EV-PROMO-003
- **Confidence:** Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-006 [High] Enforce no-stacking rule at POS / promotion engine

- **Action:** Block loyalty/coupon discounts on promoted lines (or explicitly approve stacking in the promotion setup so expected price reflects it), then re-run this detector to confirm leakage falls.
- **Rationale:** 380 promoted lines stacked a loyalty discount, leaking 801.92 vs policy-expected price.
- **Expected effect:** Recovers stacking leakage if the policy assumption is correct; confirm policy intent first.
- **Evidence:** EV-LEAK-DISCOUNT_STACKING, EV-LEAK-TOTAL
- **Confidence:** Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-007 [High] Audit price-file / shelf-edge vs POS charged prices

- **Action:** Reconcile the promotion price file to POS for the SKUs in the leaking-promotions table; check effective-date handling on promotion start/end days.
- **Rationale:** 690 lines charged below policy-expected price with no discount component explaining it (1,630.68). Overcharges are tracked separately.
- **Expected effect:** Stops unexplained undercharging; also reduces overcharge risk to customers.
- **Evidence:** EV-LEAK-PRICE_MISMATCH_UNDERCHARGE, EV-LEAK-TOTAL
- **Confidence:** Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-008 [Medium] Review returns policy for the concentrated-returns segment

- **Action:** Human-review the flagged segment pattern (receipt requirements, refund-to-original-tender, refund-at-price-paid enforcement). Do not act against individuals on this signal alone.
- **Rationale:** 12 synthetic customers account for 255 returns with 207.52 refund excess above price paid.
- **Expected effect:** Reduces refund-excess leakage while protecting legitimate returns.
- **Evidence:** EV-RETURNS-PATTERN, EV-LEAK-RETURNS_REFUND_EXCESS
- **Confidence:** Low-Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

### REC-009 [High] Expedite replenishment for highest stockout-risk store/SKUs

- **Action:** Prioritise replenishment / inter-store transfer for: STORE-02 SKU-0066 (0.0 days cover vs 3d lead time); STORE-03 SKU-0076 (0.0 days cover vs 5d lead time); STORE-07 SKU-0102 (0.0 days cover vs 4d lead time).
- **Rationale:** 19 of the top-25 risk rows are HIGH/CRITICAL on latest snapshot vs trailing-14-day demand.
- **Expected effect:** Protects promoted-SKU availability; stockouts during a promotion waste the discount funding.
- **Evidence:** EV-STOCK-STORE-02-SKU-0066, EV-STOCK-STORE-03-SKU-0076, EV-STOCK-STORE-07-SKU-0102
- **Confidence:** Medium (observational)
- **Data-quality status:** PASS (11/11 gates)

## Data quality gates

| Check | Object | Status | Observed | Threshold |
|---|---|---|---|---|
| row_count_positive | silver_basket_lines | PASS | 70568 | > 0 |
| gold_matches_silver | gold_fact_basket_line | PASS | 70568 vs silver 70568 | equal |
| line_id_unique | silver_basket_lines | PASS | 0 | 0 |
| referential_sku | silver_basket_lines | PASS | 0 | 0 |
| referential_store | silver_basket_lines | PASS | 0 | 0 |
| price_quantity_sane | silver_basket_lines | PASS | 0 | 0 |
| promo_dates_discount_sane | silver_promotions | PASS | 0 | 0 |
| returns_reference_lines | silver_returns | PASS | 0 | 0 |
| inventory_non_negative | silver_inventory_snapshots | PASS | 0 | 0 |
| quarantine_rate | quarantine | PASS | 0.0000% | < 1% |
| scd2_no_overlap | dim_product_scd2 | PASS | 0 | 0 |

## Method, assumptions and limitations

- Synthetic data only; injected patterns being detected again is a pipeline check, not a real-world finding.
- Lift/cannibalization use a 14-day pre-promotion baseline with no control group and no seasonality, weekend, competitor or concurrent-promotion adjustment: observational screening signals, not causal proof.
- Policy assumption: loyalty discounts must not stack on promotions. If stacking is actually intended, 'stacking leakage' is a pricing-policy question, not a loss.
- Margin excludes labour, shrink beyond returns excess, overheads and basket halo effects; vendor funding is credited at the stated funding percentage.
- Promotions apply to all stores; store-level promotion variation and price elasticity estimation are out of scope.
- Returns flags are segment-level screening patterns requiring human review, never individual accusations.

## Lineage footer

- Run ID: `RUN-42-90d-12s-120p` (seed 42)
- Source record counts: products=120, stores=12, product_versions=140, store_versions=14, promotions=60, basket_lines=70,568, returns=1,455, inventory_snapshots=43,200, competitor_prices=4,680
- Layer row counts: dim_product_scd2=140, dim_store_scd2=14, silver_promotions=60, silver_returns=1,455, silver_inventory_snapshots=43,200, silver_competitor_prices=4,680, silver_basket_lines=70,568, duplicate_basket_lines_dropped=0, gold_fact_basket_line=70,568, gold_fact_returns=1,455, gold_promo_performance=60, gold_recommendations=9, evidence_registry=92
- Lineage edges: source:products -> bronze_products (120); source:stores -> bronze_stores (12); source:product_versions -> bronze_product_versions (140); source:store_versions -> bronze_store_versions (14); source:promotions -> bronze_promotions (60); source:basket_lines -> bronze_basket_lines (70,568); source:returns -> bronze_returns (1,455); source:inventory_snapshots -> bronze_inventory_snapshots (43,200); source:competitor_prices -> bronze_competitor_prices (4,680); bronze_product_versions -> dim_product_scd2 (140); bronze_store_versions -> dim_store_scd2 (14); bronze_promotions -> silver_promotions (60); bronze_returns -> silver_returns (1,455); bronze_inventory_snapshots -> silver_inventory_snapshots (43,200); bronze_competitor_prices -> silver_competitor_prices (4,680); bronze_basket_lines -> silver_basket_lines (70,568); silver_basket_lines+dim_product_scd2+dim_store_scd2 -> gold_fact_basket_line (70,568); silver_returns -> gold_fact_returns (1,455); gold_fact_basket_line -> mart_category_kpi (8); gold_fact_basket_line -> mart_store_kpi (12); gold_fact_basket_line -> mart_daily_sales (90)
- Evidence registry: every EV-* ID above resolves in the `evidence_registry` table to its metric, source tables, supporting-record count, sample record IDs, confidence and DQ status.
