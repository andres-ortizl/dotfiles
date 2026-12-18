# Pack: measurement

Trigger: an acceptance criterion compares a number (a benchmark, an eval, latency, cost), a slice adds telemetry, or a slice changes a query on a large table.
Last used: -

- A comparison uses a baseline measured the same day where the slice will run. A query plan seeds and ANALYZEs every joined table, and runs for an empty, a small and a busy parent, past 1,000 rows per parent and with rows older than the rest.
- A slice that adds telemetry has the signal visible in the environment's observability tool as its criterion.
