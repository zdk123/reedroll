# Agent Instructions for `reedroll`

## Project Constraints
- Zero third-party Python runtime dependencies (stdlib only; `ffmpeg` is an optional external binary).
- Target Python 3.9+.
- Run tests with `PYTHONPATH=src python3 -m unittest discover -s tests -v`.

## Commit Rules
- Prefixed, short single-line titles only (e.g., `feat:`, `fix:`, `docs:`, `test:`, `chore:`, `ci:`).
- **No commit body** and **no signature or trailing lines** (no `Co-Authored-By`, `Signed-off-by`, etc.).
- Keep commits small and logically connected.
