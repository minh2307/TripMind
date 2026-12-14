{{ config(materialized='table') }}

SELECT
    CAST(strftime(CAST(t.event_time AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
    au.admin_unit_sk,
    COALESCE(CAST(t.category AS VARCHAR), 'ALL') AS category,
    COUNT(*)::INTEGER AS search_count,
    SUM(CASE WHEN t.zero_result THEN 1 ELSE 0 END)::INTEGER AS zero_result_count
FROM {{ source('staging', 'stg_search_telemetry') }} t
LEFT JOIN {{ ref('gold_dim_administrative_unit') }} au
  ON au.admin_unit_id = t.admin_unit_id
 AND au.is_current = TRUE
GROUP BY 1, 2, 3
