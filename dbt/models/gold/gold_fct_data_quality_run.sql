{{ config(materialized='table') }}

SELECT
    run_id,
    CAST(strftime(CAST(executed_at AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
    layer,
    CAST(records_in AS INTEGER) AS records_in,
    CAST(records_passed AS INTEGER) AS records_passed,
    CAST(records_quarantined AS INTEGER) AS records_quarantined,
    CAST(schema_drift_detected AS BOOLEAN) AS schema_drift_detected,
    CAST(executed_at AS TIMESTAMP) AS executed_at
FROM {{ source('staging', 'stg_dq_runs') }}
