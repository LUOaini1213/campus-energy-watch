-- 第 3 步：是不是全园都这样，或者正好放假？看全园同种表那几天是平时的几倍，再看这栋楼自己是几倍。
SELECT r.meter, AVG(r.campus_times) AS campus_times, MIN(r.campus_times) AS campus_low, MAX(r.campus_times) AS campus_high,
       SUM(r.kwh) FILTER (r.building_id = $building AND r.expected_rule1 IS NOT NULL)
         / SUM(r.expected_rule1) FILTER (r.building_id = $building AND r.kwh IS NOT NULL) AS this_building_times,
       COUNT(DISTINCT r.d) FILTER (c.is_holiday) AS holidays
FROM rule2 r JOIN calendar c USING (d)
WHERE r.part = 'day' AND r.d BETWEEN $from::DATE AND $to::DATE
GROUP BY r.meter
ORDER BY r.meter;
