{{ config(materialized='table') }}

WITH enriched_clicks AS (
    SELECT
        CAST(strftime(CAST(c.event_time AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
        au.admin_unit_sk,
        dp.partner_sk,
        c.service_group,
        c.attribution_type,
        c.creator_guide_id,
        c.session_hash,
        COALESCE(c.estimated_commission_vnd, dp.default_net_commission_vnd, 0)::BIGINT AS net_commission_vnd,
        CASE
            WHEN c.attribution_type = 'PLATFORM_DIRECT' THEN 0
            WHEN gp.is_verified_local_guide = TRUE THEN 45
            ELSE 35
        END AS guide_share_pct
    FROM {{ source('staging', 'stg_affiliate_clicks') }} c
    JOIN {{ ref('gold_dim_affiliate_partner') }} dp
      ON dp.partner_id = c.partner_id
    LEFT JOIN {{ ref('gold_dim_administrative_unit') }} au
      ON au.admin_unit_id = c.admin_unit_id
     AND au.is_current = TRUE
    LEFT JOIN {{ source('staging', 'stg_guide_profiles') }} gp
      ON gp.user_id = c.creator_guide_id
    WHERE c.is_self_click = FALSE
)
SELECT
    date_key,
    admin_unit_sk,
    partner_sk,
    service_group,
    attribution_type,
    creator_guide_id,
    COUNT(*)::INTEGER AS click_count,
    COUNT(DISTINCT COALESCE(session_hash, 'anon'))::INTEGER AS unique_session_count,
    -- Click-level values are estimates only; confirmed payouts require partner conversion settlement (T032).
    SUM(net_commission_vnd)::BIGINT AS estimated_commission_vnd,
    SUM(net_commission_vnd)::BIGINT AS estimated_click_commission_vnd,
    SUM((net_commission_vnd * guide_share_pct) // 100)::BIGINT AS guide_share_vnd,
    (SUM(net_commission_vnd) - SUM((net_commission_vnd * guide_share_pct) // 100))::BIGINT AS platform_share_vnd
FROM enriched_clicks
GROUP BY 1, 2, 3, 4, 5, 6
