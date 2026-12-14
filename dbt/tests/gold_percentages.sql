SELECT * FROM {{ ref('gold_fct_provincial_coverage') }}
WHERE pct_has_hours NOT BETWEEN 0 AND 100 OR pct_has_price NOT BETWEEN 0 AND 100
   OR pct_stale NOT BETWEEN 0 AND 100 OR total_pois < 0 OR quarantine_count < 0
