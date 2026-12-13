-- Same-SKU channel comparison: one row per channel for one SKU, including unlisted channels.
-- Parameters: :sku, :start, :end.
WITH scoped AS (
    SELECT * FROM v_sales WHERE sku = :sku AND day BETWEEN :start AND :end
)
SELECT c.name AS channel,
       CASE WHEN l.sku IS NULL THEN 0 ELSE 1 END AS listed,
       COALESCE(SUM(s.available_flag), 0)        AS available_days,
       COALESCE(SUM(s.shipped_units), 0)         AS shipped_units,
       COALESCE(SUM(s.returned_units), 0)        AS returned_units,
       COALESCE(SUM(s.net_units), 0)             AS net_units,
       COALESCE(SUM(s.gross_paise), 0)           AS gross_paise,
       COALESCE(SUM(s.discount_paise), 0)        AS discount_paise,
       COALESCE(SUM(s.refund_paise), 0)          AS refund_paise,
       COALESCE(SUM(s.net_revenue_paise), 0)     AS net_revenue_paise,
       COALESCE(SUM(s.cogs_paise), 0)            AS cogs_paise,
       COALESCE(SUM(s.fee_paise), 0)             AS fee_paise,
       COALESCE(SUM(s.fulfillment_paise), 0)     AS fulfillment_paise,
       COALESCE(SUM(s.return_cost_paise), 0)     AS return_cost_paise,
       COALESCE(SUM(s.ad_paise), 0)              AS ad_paise,
       COALESCE(SUM(s.pre_ad_paise), 0)          AS pre_ad_paise,
       COALESCE(SUM(s.contribution_paise), 0)    AS contribution_paise
FROM channels AS c
LEFT JOIN listings AS l ON l.channel_id = c.channel_id AND l.sku = :sku
LEFT JOIN scoped   AS s ON s.channel_id = c.channel_id
GROUP BY c.channel_id, c.name, l.sku
ORDER BY c.channel_id;
