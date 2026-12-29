-- 8. 规则二：把全园一起的变化除掉。
-- 每块表算「实际 ÷ 规则一预期」，当天全园同种表取中位数。大家都多用两成，多半是天热或开学，不算谁的错。
CREATE OR REPLACE TABLE rule2 AS
WITH size_2016 AS (
    SELECT building_id, meter, part, AVG(kwh) AS mean_2016
    FROM rule1
    WHERE d < DATE '2017-01-01'
    GROUP BY building_id, meter, part
),
ratio AS (
    SELECT r.*, s.mean_2016,
           CASE WHEN r.expected >= 0.05 * s.mean_2016 THEN r.kwh / r.expected END AS times
    FROM rule1 r JOIN size_2016 s USING (building_id, meter, part)
)
SELECT building_id, meter, part, d, kwh, mean_2016, expected AS expected_rule1,
       COALESCE(MEDIAN(times) OVER (PARTITION BY meter, part, d), 1)            AS campus_times,
       expected * COALESCE(MEDIAN(times) OVER (PARTITION BY meter, part, d), 1) AS expected
FROM ratio;
