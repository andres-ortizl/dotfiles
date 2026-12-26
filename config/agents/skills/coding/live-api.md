# Live API, real binary or page

- Build a request from the SDK or the schema of the API, never from guessed field names. Keep the status and the body of every response that is not 2xx.
- To claim what a class, an endpoint or a page does, run that same thing.
- When the tests replace a binary or a service with a fake, one check runs the real one on the real path. A fake that always says yes hides a refusal.
- A test that replaces the hook or the provider under test proves nothing about how it is connected.
- For a page, open it on the stack of the change and link the screenshot.
- For threads, signals or exit, run it in a pseudo-terminal and interrupt it.
