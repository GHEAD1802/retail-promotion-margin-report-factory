"""OPTIONAL PySpark scale-out sketch — REFERENCE ONLY, NOT EXECUTED.

At default scale (~120k synthetic events) SQLite is the right tool and the
whole run takes seconds. This sketch documents the migration path if basket
lines reached hundreds of millions: bronze JSON -> partitioned Parquet
(sale_date/store_id), silver dedupe via dropDuplicates on line_id with a
watermark, gold facts as Delta/Iceberg tables, and the same leakage
classification expressed as Spark SQL. PySpark is not a dependency here
and no Spark job has been run for this project.

# from pyspark.sql import functions as F
# lines = spark.read.parquet("bronze/basket_lines") \
#     .dropDuplicates(["line_id"]) \
#     .withColumn("policy_expected",
#                 F.when(F.col("promo_id") != "", F.col("expected_unit_price"))
#                  .otherwise(F.col("expected_unit_price")
#                             * (1 - F.col("loyalty_discount_pct")))) \
#     .withColumn("leakage_amount",
#                 F.greatest(F.col("policy_expected")
#                            - F.col("charged_unit_price"), F.lit(0))
#                 * F.col("quantity"))
"""
