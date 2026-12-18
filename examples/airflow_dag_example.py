"""OPTIONAL Airflow DAG sketch — REFERENCE ONLY, NOT EXECUTED.

Shows how the CLI pipeline would be scheduled in production. Airflow is not
a dependency of this project and this file is never imported by the core
pipeline or tests. Do not claim Airflow experience from this sketch alone;
it demonstrates orchestration shape (generate -> ingest -> transform ->
DQ gate -> report), with the DQ task failing the DAG run on gate failure
instead of publishing a degraded report silently.
"""
# from airflow import DAG
# from airflow.operators.bash import BashOperator
# from datetime import datetime
#
# with DAG("retail_decision_report_factory", schedule="@weekly",
#          start_date=datetime(2025, 1, 6), catchup=False) as dag:
#     run_pipeline = BashOperator(
#         task_id="run_pipeline",
#         bash_command="PYTHONPATH=src python -m retail_report_factory.cli "
#                      "run --output-dir outputs/{{ ds }}")
#     # A downstream task would check kpi_summary.json dq_status and alert
#     # the category team instead of emailing a report built on failed gates.
