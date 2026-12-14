SELECT 'poi' AS mart FROM {{ ref('gold_fct_poi_snapshot_daily') }} f
LEFT JOIN {{ ref('gold_dim_administrative_unit') }} a USING(admin_unit_sk)
LEFT JOIN {{ ref('gold_dim_data_source') }} s USING(source_sk)
LEFT JOIN {{ ref('gold_dim_date') }} d USING(date_key)
WHERE a.admin_unit_sk IS NULL OR s.source_sk IS NULL OR d.date_key IS NULL
UNION ALL
SELECT 'coverage' FROM {{ ref('gold_fct_provincial_coverage') }} f
LEFT JOIN {{ ref('gold_dim_administrative_unit') }} a ON a.admin_unit_sk=f.province_unit_sk
LEFT JOIN {{ ref('gold_dim_date') }} d USING(date_key)
WHERE a.admin_unit_sk IS NULL OR d.date_key IS NULL
UNION ALL
SELECT 'dq' FROM {{ ref('gold_fct_data_quality_run') }} f LEFT JOIN {{ ref('gold_dim_date') }} d USING(date_key) WHERE d.date_key IS NULL
UNION ALL
SELECT 'affiliate' FROM {{ ref('gold_fct_affiliate_attribution_daily') }} f
LEFT JOIN {{ ref('gold_dim_date') }} d USING(date_key)
LEFT JOIN {{ ref('gold_dim_administrative_unit') }} a USING(admin_unit_sk)
WHERE d.date_key IS NULL OR (f.admin_unit_sk IS NOT NULL AND a.admin_unit_sk IS NULL)
