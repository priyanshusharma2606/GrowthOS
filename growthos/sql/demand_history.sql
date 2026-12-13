-- Pooled physical demand: shipped units summed across all channels per SKU and day.
-- A SKU-day is available when at least one listed channel was in stock.
SELECT s.sku,
       s.day,
       SUM(s.shipped_units)   AS shipped_units,
       MAX(s.available_flag)  AS available_flag,
       SUM(s.pre_ad_paise)    AS pre_ad_paise
FROM v_sales AS s
JOIN listings AS l ON l.sku = s.sku AND l.channel_id = s.channel_id
WHERE s.day <= :end
  AND (:skus IS NULL OR s.sku IN (SELECT value FROM json_each(:skus)))
GROUP BY s.sku, s.day
ORDER BY s.sku, s.day;
