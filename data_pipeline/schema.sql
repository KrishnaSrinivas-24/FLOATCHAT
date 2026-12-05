-- FloatChat schema. One row = one QC-passed depth reading of one ARGO profile.
DROP TABLE IF EXISTS argo_profiles;
CREATE TABLE argo_profiles (
    id            BIGSERIAL PRIMARY KEY,
    float_id      INTEGER          NOT NULL,
    cycle_number  INTEGER          NOT NULL,
    data_mode     CHAR(1)          NOT NULL,  -- R real-time, A adjusted, D delayed (scientist-checked)
    profile_date  TIMESTAMP        NOT NULL,  -- UTC
    latitude      DOUBLE PRECISION NOT NULL,
    longitude     DOUBLE PRECISION NOT NULL,
    pressure      REAL             NOT NULL,  -- dbar, about 1 m of depth per dbar
    temperature   REAL,                       -- degrees Celsius, NULL if QC failed
    salinity      REAL                        -- practical salinity (PSU), NULL if QC failed
);
CREATE INDEX argo_profiles_float_date ON argo_profiles (float_id, profile_date);
CREATE INDEX argo_profiles_date ON argo_profiles (profile_date);
CREATE INDEX argo_profiles_latlon ON argo_profiles (latitude, longitude);
