{{ config(materialized='table') }}

SELECT
    md5(unit_code || ':' || version) AS admin_unit_sk,
    admin_unit_id,
    unit_code,
    name,
    normalized_name,
    level_type,
    sub_type,
    parent_code,
    version,
    legal_reference,
    CAST(effective_from AS DATE) AS effective_from,
    CAST(effective_to AS DATE) AS effective_to,
    CAST(is_current AS BOOLEAN) AS is_current
FROM {{ source('staging', 'stg_admin_units') }}
