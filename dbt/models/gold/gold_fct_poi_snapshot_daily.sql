{{ config(materialized='table') }}

SELECT
    CAST(strftime(CAST('{{ var('processing_date', '1970-01-01') }}' AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
    d.destination_sk,
    d.admin_unit_sk,
    ds.source_sk,
    d.data_quality_score AS dq_score,
    (d.opening_hours_json IS NOT NULL) AS has_opening_hours,
    (d.estimated_ticket_price_vnd IS NOT NULL) AS has_ticket_price,
    d.is_stale
FROM {{ ref('gold_dim_destination') }} d
JOIN {{ ref('gold_dim_data_source') }} ds
  ON ds.source_name = d.primary_source
