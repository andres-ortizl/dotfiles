# Measurement

- Compare with a baseline that you measured on the same day, in the place where the change will run.
- For a query plan, fill every joined table and update its statistics (`ANALYZE`). Run it for an empty, a small and a busy parent, with more than 1,000 rows per parent and with rows older than the rest.
- To know if slow calls come from contention, group them by start time (end minus duration), not by end time.
- For new telemetry, the check is that the signal shows in the observability tool of the environment.
