# Pack: generated files

Trigger: a slice regenerates a committed file (an API spec, a client, a type file, a catalog).
Last used: deps-stack-refresh-2026-11

- A generated file belongs to the slice whose change makes its drift check fail. A grep criterion over a tree that holds generated files names each one as in or out. Drift checks that compare the tree with the index pass only once the regenerated files are staged.
