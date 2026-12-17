-- Gold KPI marts. This file IS executed by transformations.build_gold_facts
-- (embedded fallback in that module mirrors it for packaged runs).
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
