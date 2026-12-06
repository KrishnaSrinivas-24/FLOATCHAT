# Eval datasets

`holdout.jsonl` was written on 2026-12-05, before any fix to the ETL, the SQL generation or the prompts,
and before the current pipeline was run on any question. Do not tune anything against it. Once a fix round
has been scored on it, it is spent: write a new held-out set before the next round.

Fields: `id`, `intent` (data, conversational, out_of_scope, unsafe), `question`, and for data questions
`gold_sql` (PostgreSQL over the `argo_profiles` columns float_id, profile_date, latitude, longitude,
pressure, temperature, salinity) and optional `compare: "set"` (row order does not matter).

Definitions used by the gold SQL: one row is one depth reading; a profile is one (float_id, profile_date);
"surface" means pressure under 10 dbar.
