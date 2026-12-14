{{ config(materialized='table') }}

WITH quarantine_by_prov AS (
    SELECT
        json_extract_string(raw_payload_json, '$.province_code') AS province_code,
        COUNT(*)::INTEGER AS quarantine_count
    FROM {{ source('staging', 'stg_quarantine_poi') }}
    GROUP BY 1
)
SELECT
    CAST(strftime(CAST('{{ var('processing_date', '1970-01-01') }}' AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
    au.admin_unit_sk AS province_unit_sk,
    au.unit_code AS province_code,
    au.name AS province_name,
    COUNT(d.destination_id)::INTEGER AS total_pois,
    COALESCE(ROUND(100.0 * SUM(CASE WHEN d.opening_hours_json IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(d.destination_id), 0), 2), 0.0)::DOUBLE AS pct_has_hours,
    COALESCE(ROUND(100.0 * SUM(CASE WHEN d.estimated_ticket_price_vnd IS NOT NULL THEN 1 ELSE 0 END) / NULLIF(COUNT(d.destination_id), 0), 2), 0.0)::DOUBLE AS pct_has_price,
    COALESCE(ROUND(100.0 * SUM(CASE WHEN d.is_stale THEN 1 ELSE 0 END) / NULLIF(COUNT(d.destination_id), 0), 2), 0.0)::DOUBLE AS pct_stale,
    COALESCE(ROUND(AVG(d.data_quality_score), 2), 0.0)::DOUBLE AS avg_dq_score,
    COALESCE(MAX(q.quarantine_count), 0)::INTEGER AS quarantine_count
FROM {{ ref('gold_dim_administrative_unit') }} au
LEFT JOIN {{ ref('gold_dim_destination') }} d
  ON d.province_code = au.unit_code
LEFT JOIN quarantine_by_prov q
  ON q.province_code = au.unit_code
WHERE au.level_type = 'PROVINCE_CITY'
  AND au.is_current = TRUE
GROUP BY au.admin_unit_sk, au.unit_code, au.name
