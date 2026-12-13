-- All rows at native grain (day × SKU × channel) inside an analysis scope.
-- Parameters: :start, :end (ISO dates), :skus / :channels (JSON arrays or NULL = all).
SELECT v.*
FROM v_sales AS v
WHERE v.day BETWEEN :start AND :end
  AND (:skus IS NULL OR v.sku IN (SELECT value FROM json_each(:skus)))
  AND (:channels IS NULL OR v.channel IN (SELECT value FROM json_each(:channels)))
ORDER BY v.day, v.sku, v.channel_id;
