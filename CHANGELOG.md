# Changelog

## 0.2.0

- Added `reedroll draft` (`src/reedroll/draft.py`) for monophonic note extraction and MusicXML 4.0 export, with variable-Q Goertzel scoring, harmonic ghost suppression, elastic bar-grid alignment, micro-ornament and fiddle-slide passes, and instrument profiles (`default`, `accordion`, `fiddle`, `lofi`).
- Added modal and directional scale priors (`--scale`, e.g. `minor_pentatonic`, `hijaz`, `dorian`, or `TONIC:SCALE`) with soft penalties on out-of-scale notes and downward moves into out-of-scale pitches (`--scale-penalty`, `--downward-penalty`).
- Added onset-flux and stationary `3f+6f` chord-bleed suppression (`--suppress-bleed`, `--flux-weight`, `compute_onset_flux`) to keep sustained left-hand chords out of melody gaps.
- Added ornament-span tagging (`OrnamentSpan`, `tag_ornament_span`, `auto_detect_ornament_spans`, patch op `tag_ornament`) and 2-staff Compact + Written-Out MusicXML export (`--two-staff`, `--auto-tag`, `reedroll export`).
- Added `reedroll patch`, `reedroll diff`, and `reedroll stats` (`src/reedroll/patch.py`) for replayable score edits with conflict checking and SHA-256 verification.
- Added the transcription workflow guide (`skills/reedroll-transcribe/SKILL.md`), a side-by-side MuseScore 4 review renderer (`tools/render_review.py`), and vector logos (`docs/logo.svg`, `docs/logo-icon.svg`).
- Added CC0 and CC BY comparison demos (`examples/build_demo.py`) for Tatar bayan, Swedish accordion, Serbian harmonika, Irish fiddle, and Greek Rebetiko accordion, backed by `examples/patches/*.patch.json`.

## 0.1.0

- Initial release: Goertzel piano roll (`reedroll roll`), tuning offset estimator (`reedroll tune`), and pitch-preserved slow-clip slicer (`reedroll clip`).
