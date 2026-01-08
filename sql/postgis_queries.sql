-- PostGIS queries for GreenAreasAnalysis
-- Table defaults: districts(name, geom), green_areas(name, geom)

-- 1) Площади районов
SELECT
    d.name AS district_name,
    ST_Area(ST_Transform(d.geom, 3857)) AS district_area_m2
FROM districts d
ORDER BY district_area_m2 DESC;

-- 2) Топ зелёных зон по площади
SELECT
    COALESCE(g.name, 'Без названия') AS green_name,
    ST_Area(ST_Transform(g.geom, 3857)) AS green_area_m2
FROM green_areas g
ORDER BY green_area_m2 DESC
LIMIT 50;

-- 3) Статистика зелёных зон по району (по центроиду)
SELECT
    d.name AS district_name,
    COUNT(g.*) AS green_count,
    COALESCE(SUM(ST_Area(ST_Transform(g.geom, 3857))), 0) AS green_area_m2
FROM districts d
LEFT JOIN green_areas g
  ON ST_Contains(d.geom, ST_Centroid(g.geom))
WHERE d.name = 'Центральный район'
GROUP BY d.name;

-- 4) Соотношение зелёных зон по районам (доля от площади района)
SELECT
    d.name AS district_name,
    ST_Area(ST_Transform(d.geom, 3857)) AS district_area_m2,
    COUNT(g.*) AS green_count,
    COALESCE(SUM(ST_Area(ST_Transform(g.geom, 3857))), 0) AS green_area_m2,
    CASE
        WHEN ST_Area(ST_Transform(d.geom, 3857)) > 0
        THEN COALESCE(SUM(ST_Area(ST_Transform(g.geom, 3857))), 0)
             / ST_Area(ST_Transform(d.geom, 3857)) * 100
        ELSE 0
    END AS green_ratio_percent
FROM districts d
LEFT JOIN green_areas g
  ON ST_Contains(d.geom, ST_Centroid(g.geom))
GROUP BY d.name, d.geom
ORDER BY green_ratio_percent DESC;

-- 5) Самый зелёный район (по доле зелени)
SELECT
    d.name AS district_name,
    COUNT(g.*) AS green_count,
    COALESCE(SUM(ST_Area(ST_Transform(g.geom, 3857))), 0) AS green_area_m2,
    CASE
        WHEN ST_Area(ST_Transform(d.geom, 3857)) > 0
        THEN COALESCE(SUM(ST_Area(ST_Transform(g.geom, 3857))), 0)
             / ST_Area(ST_Transform(d.geom, 3857)) * 100
        ELSE 0
    END AS green_ratio_percent
FROM districts d
LEFT JOIN green_areas g
  ON ST_Contains(d.geom, ST_Centroid(g.geom))
GROUP BY d.name, d.geom
ORDER BY green_ratio_percent DESC
LIMIT 1;

-- 6) Топ районов по площади зелени
SELECT
    d.name AS district_name,
    COALESCE(SUM(ST_Area(ST_Transform(g.geom, 3857))), 0) AS green_area_m2
FROM districts d
LEFT JOIN green_areas g
  ON ST_Contains(d.geom, ST_Centroid(g.geom))
GROUP BY d.name
ORDER BY green_area_m2 DESC
LIMIT 5;

-- 7) Ближайшая зелёная зона к точке
SELECT
    COALESCE(g.name, 'Без названия') AS green_name,
    ST_Distance(
        ST_Transform(g.geom, 3857),
        ST_Transform(ST_SetSRID(ST_Point(30.3351, 59.9343), 4326), 3857)
    ) AS distance_m
FROM green_areas g
ORDER BY g.geom <-> ST_SetSRID(ST_Point(30.3351, 59.9343), 4326)
LIMIT 1;

-- 8) Зелёные зоны внутри bbox
SELECT
    COUNT(*) AS green_count,
    COALESCE(SUM(ST_Area(ST_Transform(g.geom, 3857))), 0) AS green_area_m2
FROM green_areas g
WHERE g.geom && ST_MakeEnvelope(30.2, 59.8, 30.5, 59.99, 4326);

-- 9) Площадь буферов вокруг зелёных зон (50 м)
SELECT
    COUNT(*) AS green_count,
    COALESCE(SUM(ST_Area(ST_Buffer(ST_Transform(g.geom, 3857), 50))), 0) AS buffer_area_m2
FROM green_areas g;

-- 10) Площадь пересечения зелёных зон с районом
SELECT
    d.name AS district_name,
    COUNT(g.*) AS green_count,
    COALESCE(SUM(
        ST_Area(ST_Transform(ST_Intersection(d.geom, g.geom), 3857))
    ), 0) AS intersection_area_m2
FROM districts d
JOIN green_areas g
  ON ST_Intersects(d.geom, g.geom)
WHERE d.name = 'Центральный район'
GROUP BY d.name;
