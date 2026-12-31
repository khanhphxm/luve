# luve

A Luau toolkit written entirely in Blood: language server, analyzer, formatter,
minifier and bundler on one shared core.

## Development

Read the `blood` skill before writing Blood code.

- Iterate with `blood test`.
- Before finishing, run `blood check`, `blood lint`, and the build below.
- Always build with the experimental backend:

  ```sh
  BLOOD_DEV_BACKEND=<arm64|x64> blood build --dev --no-fallback
  ```

If the backend fails, report the failure. Never switch backends or remove
`--no-fallback` to get a passing build.

## Code quality

- Prefer straightforward code over clever code.
- Introduce abstractions when they simplify existing code, not anticipated needs.
- Reuse existing functionality before writing your own.
- Remove dead code and obsolete implementations when replacing them.
- Avoid unnecessary allocations, copies, and repeated work.
- Make intent clear through names, types, and control flow.
- Comment only to explain non-obvious decisions, constraints, or invariants.
- No section banners, code narration, commented-out code, or change history.

## Testing

- Test observable behavior, not implementation details.
- Every test must catch a plausible bug. Skip trivial assertions,
  redundant coverage, and tests written solely to increase coverage.
- For bug fixes, demonstrate that the regression test fails without the fix.
- Keep tests in sibling `*_tests.blood` files. Extend existing suites
  before creating new ones.
- Use the smallest input that demonstrates the behavior.
