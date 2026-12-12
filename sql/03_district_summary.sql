-- Postcode-district scorecard over the last 12 months of sales.
-- residual = log(actual / model value); negative = sold below comparable homes.
CREATE OR REPLACE TABLE district_summary AS
SELECT district,
       mode(borough)                                   AS borough,
       count(*)                                        AS sales_12m,
       median(price)                                   AS median_price,
       median(CASE WHEN ptype = 'F' THEN price END)    AS median_flat,
       median(CASE WHEN ptype <> 'F' THEN price END)   AS median_house,
       avg(CASE WHEN ptype = 'F' THEN 1 ELSE 0 END)    AS flat_share,
       median(residual)                                AS median_residual,
       avg(CASE WHEN residual < ln(0.9) THEN 1 ELSE 0 END) AS share_10pct_below
FROM scored
WHERE sale_date > (SELECT max(sale_date) FROM scored) - INTERVAL 12 MONTH
GROUP BY district
HAVING count(*) >= 15
ORDER BY median_residual;
