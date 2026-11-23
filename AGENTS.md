# Agent Instructions for `reedroll`

## Project constraints
- Zero third-party Python runtime dependencies (stdlib only; `ffmpeg` is an optional external binary).
- Target Python 3.9+.
- Run tests with `PYTHONPATH=src python3 -m unittest discover -s tests -v`.

## Commit rules
- Prefixed, short single-line titles only (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `ci:`).
- No commit body and no signature or trailing lines (no `Co-Authored-By`, `Signed-off-by`, etc.).
- Keep commits small and logically connected.
