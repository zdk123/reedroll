# Contributing to `reedroll`

Keep runtime dependencies at zero: Python standard library only, with optional `ffmpeg` calls via `subprocess`.

## Commit rules

- Use a short, prefixed single-line title (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`, `ci:`).
- No commit body, and no signatures or trailing lines (no `Signed-off-by`, `Co-Authored-By`, etc.).
- Keep commits small and focused on one logical change.

Examples:
- `fix: handle E# and B# enharmonic note names`
- `test: add CLI integration tests for tune and roll`
- `docs: add vintage vinyl walkthrough to README`

## Running tests

Run the test suite with `unittest` (or `pytest` if you have it):

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
