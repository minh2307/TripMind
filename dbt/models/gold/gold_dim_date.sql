{{ config(materialized='table') }}

WITH date_spine AS (
    SELECT CAST(CURRENT_DATE AS DATE) AS full_date
    UNION
    SELECT DISTINCT CAST(updated_at AS DATE) AS full_date
    FROM {{ source('staging', 'stg_silver_destinations') }}
    WHERE updated_at IS NOT NULL
    UNION
    SELECT DISTINCT CAST(executed_at AS DATE) AS full_date
    FROM {{ source('staging', 'stg_dq_runs') }}
    WHERE executed_at IS NOT NULL
)
SELECT
    CAST(strftime(full_date, '%Y%m%d') AS INTEGER) AS date_key,
    full_date,
    EXTRACT(YEAR FROM full_date)::INTEGER AS year,
    EXTRACT(QUARTER FROM full_date)::INTEGER AS quarter,
    EXTRACT(MONTH FROM full_date)::INTEGER AS month,
    EXTRACT(ISODOW FROM full_date)::INTEGER AS day_of_week
FROM date_spine
