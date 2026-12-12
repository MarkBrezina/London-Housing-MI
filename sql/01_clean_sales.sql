-- Clean London residential sales from Price Paid Data.
-- Category A only (standard price-paid sales), deleted records removed,
-- "Other" property type and extreme prices excluded, duplicates collapsed.
CREATE OR REPLACE TABLE sales AS
SELECT DISTINCT ON (tid)
    tid,
    CAST(price AS BIGINT)                         AS price,
    CAST(date AS DATE)                            AS sale_date,
    date_trunc('month', CAST(date AS DATE))       AS month,
    upper(trim(postcode))                         AS postcode,
    split_part(upper(trim(postcode)), ' ', 1)     AS district,
    split_part(upper(trim(postcode)), ' ', 1) || ' ' ||
        left(split_part(upper(trim(postcode)), ' ', 2), 1) AS sector,
    ptype, new = 'Y' AS is_new, tenure,
    saon <> ''                                    AS has_saon,
    upper(trim(street))                           AS street,
    borough
FROM ppd_raw
WHERE category = 'A'
  AND status <> 'D'
  AND ptype IN ('D', 'S', 'T', 'F')
  AND borough IS NOT NULL
  AND postcode <> ''
  AND price BETWEEN 50000 AND 20000000;
