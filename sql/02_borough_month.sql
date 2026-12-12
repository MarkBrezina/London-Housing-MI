-- Monthly sales volume and median price by borough and property type.
CREATE OR REPLACE TABLE borough_month AS
SELECT borough, month, ptype,
       count(*)                AS sales,
       median(price)           AS median_price
FROM sales
GROUP BY ALL
ORDER BY borough, month, ptype;
