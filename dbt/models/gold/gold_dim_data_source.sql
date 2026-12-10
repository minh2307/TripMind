{{ config(materialized='table') }}

SELECT
    md5(source_name) AS source_sk,
    source_name,
    license_type,
    CAST(tos_approved AS BOOLEAN) AS tos_approved,
    CAST(is_active AS BOOLEAN) AS is_active
FROM {{ source('staging', 'stg_data_sources') }}
