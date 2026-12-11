-- Sprint 6: User Trip Stops schema (APP-1-09: FR-API-004 User Trips & Route Builder)
-- Depends on: 03_operational_postgis_schema.sql (demo_trips, destinations)

CREATE TABLE IF NOT EXISTS trip_stops (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trip_id          UUID NOT NULL REFERENCES demo_trips(id) ON DELETE CASCADE,
    destination_id   UUID NOT NULL REFERENCES destinations(id) ON DELETE RESTRICT,
    day_number       INTEGER NOT NULL DEFAULT 1 CHECK (day_number >= 1),
    stop_order       INTEGER NOT NULL CHECK (stop_order >= 1),
    planned_time     VARCHAR(20),
    duration_minutes INTEGER NOT NULL DEFAULT 60 CHECK (duration_minutes > 0),
    note             TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (trip_id, day_number, stop_order)
);

CREATE INDEX IF NOT EXISTS idx_trip_stops_trip_order
    ON trip_stops (trip_id, day_number, stop_order);
