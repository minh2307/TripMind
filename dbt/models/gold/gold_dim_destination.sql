{{ config(materialized='table') }}

SELECT
    md5(d.destination_id) AS destination_sk,
    d.destination_id,
    d.canonical_name,
    d.normalized_name,
    d.category,
    CAST(d.latitude AS DOUBLE) AS latitude,
    CAST(d.longitude AS DOUBLE) AS longitude,
    au.admin_unit_sk,
    d.province_code,
    d.opening_hours_json,
    CAST(d.estimated_ticket_price_vnd AS BIGINT) AS estimated_ticket_price_vnd,
    d.verification_status,
    CAST(d.data_quality_score AS INTEGER) AS data_quality_score,
    d.primary_source,
    d.description,
    (d.verification_status = 'STALE') AS is_stale,
    CAST(d.updated_at AS TIMESTAMP) AS updated_at
FROM {{ source('staging', 'stg_silver_destinations') }} d
JOIN {{ ref('gold_dim_administrative_unit') }} au
  ON au.admin_unit_id = d.admin_unit_id
 AND au.is_current = TRUE
