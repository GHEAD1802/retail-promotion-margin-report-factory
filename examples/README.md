# Optional examples — not executed

These files sketch how the batch SQLite pipeline would extend to Airflow
orchestration, Kafka near-real-time leakage alerts, PySpark scale-out, and
dbt-style warehouse models (`../sql/dbt_style_promo_performance.sql`).

They are **reference material only**: none of them run in this project, none
of their dependencies are installed, and they should not be presented as
hands-on production experience with those tools. The runnable, tested core
is Python standard library + SQLite.
