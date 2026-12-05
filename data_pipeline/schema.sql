-- FloatChat schema. One row = one QC-passed depth reading of one ARGO profile.
DROP VIEW IF EXISTS profiles;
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

-- One row per profile, so "how many profiles" is a plain COUNT(*).
CREATE VIEW profiles AS
SELECT float_id, cycle_number, MIN(data_mode) AS data_mode, MIN(profile_date) AS profile_date,
       MIN(latitude) AS latitude, MIN(longitude) AS longitude,
       COUNT(*) AS n_levels, MAX(pressure) AS max_pressure
FROM argo_profiles
GROUP BY float_id, cycle_number;
