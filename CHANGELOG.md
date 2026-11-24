# Changelog

## 0.2.0

- Added `reedroll draft` (`src/reedroll/draft.py`): pure-Python monophonic note extractor and MusicXML 4.0 drafter with variable-Q Goertzel scoring, 2nd/3rd/4th-harmonic ghost suppression, hysteresis silence gating, targeted 5 ms micro-ornament and fiddle slide passes, global/elastic beat-grid alignment, onset-first staccato detection, and instrument profiles (`default`, `accordion`, `fiddle`, `lofi`).
- Added `reedroll patch`, `reedroll diff`, and `reedroll stats` (`src/reedroll/patch.py`): order-invariant typed score mutations (`rewrite_measure`, `delete`, `replace`, `insert`, `mordent`, `merge_tie`, `grace`, `articulate`) with strict conflict checking and SHA-256 provenance.
- Added repeatable transcription cleanup skill (`skills/reedroll-transcribe/SKILL.md`) and side-by-side visual/audio review renderer (`tools/render_review.py`).
- Expanded CC0 / CC BY folk comparison demos (`examples/build_demo.py`) across Tatar bayan, Swedish accordion, Serbian harmonika, Irish fiddle, and Greek Rebetiko accordion, backed by reproducible `examples/patches/*.patch.json` files.

## 0.1.0

- Initial release: zero-dependency Goertzel pitch roll (`reedroll roll`), vintage tuning estimator (`reedroll tune`), and pitch-preserved slow-clip slicer (`reedroll clip`).
