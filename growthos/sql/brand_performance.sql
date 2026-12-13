-- Brand performance: grouped totals with weighted margin and share of contribution.
WITH scoped AS (
    SELECT v.*
    FROM v_sales AS v
    WHERE v.day BETWEEN :start AND :end
      AND (:skus IS NULL OR v.sku IN (SELECT value FROM json_each(:skus)))
      AND (:channels IS NULL OR v.channel IN (SELECT value FROM json_each(:channels)))
),
by_brand AS (
    SELECT brand,
           SUM(shipped_units)      AS shipped_units,
           SUM(net_units)          AS net_units,
           SUM(gross_paise)        AS gross_paise,
           SUM(discount_paise)     AS discount_paise,
           SUM(net_revenue_paise)  AS net_revenue_paise,
           SUM(ad_paise)           AS ad_paise,
           SUM(pre_ad_paise)       AS pre_ad_paise,
           SUM(contribution_paise) AS contribution_paise
    FROM scoped
    GROUP BY brand
)
SELECT b.*,
       CASE WHEN b.net_revenue_paise = 0 THEN NULL
            ELSE 1.0 * b.contribution_paise / b.net_revenue_paise END            AS margin,
       -- share of positive contribution only (NULL for loss-making brands), so mixed signs never give shares > 100 %
       CASE WHEN b.contribution_paise <= 0 THEN NULL
            ELSE 1.0 * b.contribution_paise
                 / SUM(CASE WHEN b.contribution_paise > 0 THEN b.contribution_paise ELSE 0 END) OVER () END AS contribution_share,
       DENSE_RANK() OVER (ORDER BY b.contribution_paise DESC)                     AS contribution_rank
FROM by_brand AS b
ORDER BY contribution_rank, b.brand;
