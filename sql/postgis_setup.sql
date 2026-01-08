-- PostGIS setup for GreenAreasAnalysis

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS districts (
    id SERIAL PRIMARY KEY,
    name TEXT,
    geom geometry(MultiPolygon, 4326),
    properties JSONB
);

CREATE TABLE IF NOT EXISTS green_areas (
    id SERIAL PRIMARY KEY,
    name TEXT,
    geom geometry(MultiPolygon, 4326),
    properties JSONB
);

CREATE INDEX IF NOT EXISTS idx_districts_geom ON districts USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_green_areas_geom ON green_areas USING GIST (geom);
