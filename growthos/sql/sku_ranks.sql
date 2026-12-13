-- SKU ranking by units, revenue and contribution (DENSE_RANK handles ties; negatives rank last).
WITH scoped AS (
    SELECT v.*
    FROM v_sales AS v
    WHERE v.day BETWEEN :start AND :end
      AND (:skus IS NULL OR v.sku IN (SELECT value FROM json_each(:skus)))
      AND (:channels IS NULL OR v.channel IN (SELECT value FROM json_each(:channels)))
),
by_sku AS (
    SELECT s.sku, p.brand, p.category, p.product_name,
           SUM(s.shipped_units)      AS shipped_units,
           SUM(s.returned_units)     AS returned_units,
           SUM(s.net_units)          AS net_units,
           SUM(s.net_revenue_paise)  AS net_revenue_paise,
           SUM(s.ad_paise)           AS ad_paise,
           SUM(s.contribution_paise) AS contribution_paise
    FROM scoped AS s
    JOIN products AS p ON p.sku = s.sku
    GROUP BY s.sku, p.brand, p.category, p.product_name
)
SELECT by_sku.*,
       DENSE_RANK() OVER (ORDER BY net_units DESC)          AS units_rank,
       DENSE_RANK() OVER (ORDER BY net_revenue_paise DESC)  AS revenue_rank,
       DENSE_RANK() OVER (ORDER BY contribution_paise DESC) AS contribution_rank,
       DENSE_RANK() OVER (PARTITION BY brand ORDER BY contribution_paise DESC) AS rank_in_brand
FROM by_sku
ORDER BY contribution_rank, sku;
