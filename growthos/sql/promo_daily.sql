-- Daily promotion results per SKU × channel inside the scope (listed pairs only).
-- Returns full-price (0 bps) and discounted days with availability, so matching can
-- use genuine zero-sales days and exclude unavailable ones.
WITH scoped AS (
    SELECT v.*
    FROM v_sales AS v
    JOIN listings AS l ON l.sku = v.sku AND l.channel_id = v.channel_id
    WHERE v.day BETWEEN :start AND :end
      AND (:skus IS NULL OR v.sku IN (SELECT value FROM json_each(:skus)))
      AND (:channels IS NULL OR v.channel IN (SELECT value FROM json_each(:channels)))
)
SELECT day, sku, channel, discount_bps, promo_id, available_flag,
       CAST(strftime('%w', day) AS INTEGER) AS weekday_sun0,
       shipped_units, net_units, net_revenue_paise, pre_ad_paise, ad_paise, contribution_paise
FROM scoped
ORDER BY sku, channel, day;
