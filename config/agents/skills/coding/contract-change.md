# Contract change

A contract is anything that others consume: a route, a schema, a tool, a wire key, a file format, behavior that users see.

- List every consumer and every place where the contract is written: docs, docstrings, schemas, generated clients. Update them in the same change. A known consumer is never out of scope.
- For behavior that users see, labels and copy are consumers too. Follow the copy rules of the repository.
- When services do not deploy at once, or the format is stored, name the version that it ships in. Test both directions: an old reader with a new writer, and a new reader with an old writer.
- A sentence about a rollout or a failure cites the function and the exact error that produce it.
- Before you move or rename a class, find where an instance is serialized by its class path: a pickle, a cache, the return value of a remote call. Run that path for real. A search for `pickle` does not find them all.
- The PR body has a `Breaking change:` line when a consumer must act.

## Generated files

- Regenerate a file in the same change that makes its drift check fail. Never edit it by hand.
- A drift check that compares the tree with the index passes only after you stage the new files.
