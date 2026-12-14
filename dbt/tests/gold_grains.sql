-- Each daily mart has one row per declared grain.
SELECT 'poi' AS mart FROM {{ ref('gold_fct_poi_snapshot_daily') }} GROUP BY date_key,destination_sk HAVING count(*) > 1
UNION ALL
SELECT 'coverage' FROM {{ ref('gold_fct_provincial_coverage') }} GROUP BY date_key,province_unit_sk HAVING count(*) > 1
UNION ALL
SELECT 'search' FROM {{ ref('gold_fct_search_demand_daily') }} GROUP BY date_key,admin_unit_sk,category HAVING count(*) > 1
UNION ALL
SELECT 'affiliate' FROM {{ ref('gold_fct_affiliate_attribution_daily') }} GROUP BY date_key,admin_unit_sk,partner_sk,service_group,attribution_type,creator_guide_id HAVING count(*) > 1
