{{ config(materialized='table') }}

SELECT
    md5(p.partner_id) AS partner_sk,
    p.partner_id,
    p.partner_name,
    p.service_group,
    p.tracking_template,
    p.default_net_commission_vnd::BIGINT AS default_net_commission_vnd,
    p.is_active
FROM {{ source('staging', 'stg_affiliate_partners') }} p
