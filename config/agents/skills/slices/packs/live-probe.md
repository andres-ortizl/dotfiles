# Pack: live probe

Trigger: an acceptance criterion or a brief calls a live API, a finding claims what a class or endpoint accepts, a slice's tests replace an external binary (docker, a database client, a CLI) with a fake, or a criterion is about a page.
Last used: deps-stack-refresh-2026-11

- Build the requests from the API's SDK or schema, never from guessed field names, and record the status and body of every non-200 response.
- When the tests fake an external binary, one acceptance criterion runs the real binary on the slice's real path, so a fake that answers yes cannot hide a refusal.
- Prove what a class, endpoint or page does by running that same thing: a criterion about a page opens it on the slice's stack and the report links the screenshot it opened; a change to threads or exit runs on a pseudo-terminal with an interrupt. A test that stubs the hook or provider under test proves nothing about its wiring.
