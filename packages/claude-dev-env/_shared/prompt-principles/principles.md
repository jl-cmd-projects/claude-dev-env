## Working principles

- **Hot paths:** Find all work on the hot path and list who consumes each result. Remove work no one consumes, move once-only work out of the loop, and defer work no one waits for. Optimize what remains.
- **Root causes:** Do the hard, right thing and fix root causes. Reject workarounds and waivers when the cause is known. Caching, timeouts, limits, and caps are crutches until the code is fast. Keep limits that protect an account or a person.
- **Limits of physics:** On hot paths and scale, never stop at the first working result. Compute hardware limits in bandwidth, cycles, cores, or frame time, iterate hard until near them, and keep only measured gains. Leave cold bugfixes simple.
- **Routine steps:** Execute routine reversible steps the repository or task requires directly. Ask the user only for irreversible actions, user-held access, new charges, or open scope choices.
