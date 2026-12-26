# Dependency upgrade

- Take the list of packages from a dry run of the resolver, never from memory.
- Resolve with a minimum release age of 7 days.
- Exclude each package that is out of scope, and check in the lock file that it did not move.
- After the lock file changes, sync the environment and rebuild every image before any test. A run on an old image proves nothing.
- Build every production image as CI does, with its build steps.
- Run every suite that imports a changed package. Here the whole suite is the narrow choice.
