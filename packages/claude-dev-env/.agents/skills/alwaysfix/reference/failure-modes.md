# Failure modes the loop catches

- Wrong-target input, where an action lands on a different window, tab, or session.
- Stale state reuse, where the run picks up an abandoned draft or a cached object.
- Redundant navigation or work after a state change.
- A mock boundary above the defect, so unit tests pass while live runs fail. End-to-end tests close this gap.
- An unhandled branch in an auth or state machine that falls through to a wrong default state.
