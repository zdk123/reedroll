# Contributing to `reedroll`

Contributions are welcome! Please keep the library zero-dependency (Python standard library only, with optional `ffmpeg` CLI integration).

## Commit Rules

- **Format**: Use a short, prefixed title (e.g., `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`, `ci:`).
- **Title only**: No commit message body and no signature or trailing lines (no `Signed-off-by`, `Co-Authored-By`, etc.).
- **Scope**: Keep commits small and logically connected.

Examples:
- `fix: handle E# and B# enharmonic note names`
- `test: add CLI integration tests for tune and roll`
- `docs: add vintage vinyl walkthrough to README`

## Running Tests

No third-party test runner is required:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

If you have `pytest` installed, `pytest` works as well.
