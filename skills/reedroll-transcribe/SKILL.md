---
name: reedroll-transcribe
description: Repeatable workflow for generating an automated reedroll transcription draft, auditing disputed ornaments acoustically, and recording minimal order-invariant cleanup patches.
---

# `reedroll-transcribe` Workflow

Use this workflow whenever transcribing a solo or lightly accompanied folk phrase with `reedroll`. Never hand-edit raw MusicXML silently: always generate an automated `ScoreDraft` first, express every correction as a single flat, order-invariant `*.patch.json` file (never stack patch layers across `draft_version` upgrades), and keep the verified `*.target.json` as the immutable musical ground truth.

## 0. Optional: Check a Reference Skeleton First

For standard traditional tunes or published arrangements, check for an existing structural skeleton before guessing meter, key, or phrase boundaries:
- **Irish / Scottish / British Isles:** The Session (`thesession.org`, ABC notation)
- **Nordic:** FolkWiki (`folkwiki.se`, ABC notation)
- **General / Jazz / Musette / Balkan:** Public scores on MuseScore (`musescore.com`), IMSLP, or local sheet-music scans

Use reference skeletons **strictly** to confirm time signature, key signature, phrase downbeats, and lowest melody note (`--lo`). Never copy ornaments, key, or phrasing blindly from a generic score; players routinely transpose, vary phrases, or add region-specific ornaments, so always verify every note against the actual recording and `reedroll` pitch roll.

## 1. Check Tuning and Generate the Automated Draft

Pick a `--profile` matching the lead instrument (`accordion`, `fiddle`, `lofi`, or `default`), and set `--lo` to the **lowest note of the melody** (not the left-hand chord register — setting `--lo` too low invites Stradella bass/chord bleed):

```bash
reedroll tune recording.mp3 --start 0 --dur 20
reedroll draft recording.mp3 \
  --start 11.02 --dur 2.80 --bpm 171.4 --time 2/4 --key Bb --measures 4 \
  --lo B4 --hi C6 --profile accordion --auto-tune \
  --out work/draft.json --musicxml work/draft.musicxml
```

If `--bpm` is omitted, `reedroll draft` estimates tempo from inter-onset intervals and prints it to stderr (verify against the audio, as fast 16th-note runs can cause half/double-time estimates). Always pass `--bpm` in quarter-notes per minute (matching MusicXML `<sound tempo>`), including for compound meters like `6/8`.

To visually and aurally audit any draft or patched score side-by-side against the pitch roll and original audio:

```bash
PYTHONPATH=src uv run --no-project --offline --python 3.11 --with pillow \
  python3 tools/render_review.py --audio recording.mp3 --draft work/draft.json --out work/review.mp4
```

## 2. Export Slowed Reference Clips and Audit Disputed Spots

Generate normal and 50% slowed pitch-preserved clips for listening, and render `work/draft.musicxml` (e.g. via MuseScore CLI) to compare by ear:

```bash
reedroll clip recording.mp3 --start 11.02 --dur 2.80 --out work/ref --speeds 1.0,0.5
```

Inspect any disputed measure or ornament window using both `hps` (clean melody) and `fundamental` (verifies whether a high note is a real reed or a 2nd-harmonic ghost of the octave below):

```bash
reedroll roll recording.mp3 --start 11.70 --dur 0.45 --lo B4 --hi C6 \
  --mode hps --win 16 --hop 10 --auto-tune --numeric
reedroll roll recording.mp3 --start 13.00 --dur 0.50 --lo Bb4 --hi C6 \
  --mode fundamental --win 20 --hop 10 --auto-tune --numeric
```

## 3. Author a Minimal, Order-Invariant `*.patch.json`

Record structured song metadata in `meta` so downstream `reedroll stats --by <field>` and parameter calibration can separate acoustic regimes:

```json
{
  "schema_version": 1,
  "draft_version": "0.2.0",
  "draft_sha256": "<sha256 printed by reedroll draft>",
  "meta": {
    "tune": "tatar_biyu",
    "split": "baseline",
    "instrument": "bayan",
    "accompaniment": "lh_bass_chords",
    "texture": "monophonic",
    "tradition": "tatar_dance",
    "tempo_feel": "steady",
    "audio_quality": "modern_clean",
    "reed_tuning": "dry"
  },
  "mutations": [
    {
      "op": "mordent",
      "measure": 2,
      "beat": 1.0,
      "dur_beats": 0.5,
      "pitches": ["F5", "G5", "F5"],
      "reason": "missed_ornament",
      "note": "25ms G5 upper mordent visible in 10ms hps table at 11.84s"
    },
    {
      "op": "delete",
      "measure": 4,
      "beat": 1.625,
      "dur_beats": 0.25,
      "expect": "Bb5",
      "reason": "octave_ghost",
      "note": "2nd harmonic of LH Bb4 chord burst"
    }
  ]
}
```

### Patch Rules (Enforced by `reedroll patch`)
- **Pre-grid timing anchors:** If rubato drift shifts an entire bar, add top-level `"bar_starts_s": [...]` or `"phase_offset_s": 0.04` and re-run `reedroll draft --bar-starts ...` instead of writing a dozen `replace` ops.
- **Disjoint Phase 1 span ops:** `delete`, `replace`, `insert` (target must currently be rest), `mordent`, `merge_tie`. Overlapping spans raise `PatchConflictError`.
- **Distinct Phase 2 point decorations:** `grace` (`pitches: []` removes a spurious grace), `articulate` (`staccato`, `slide`). Must land on a note onset after Phase 1.
- **Avoid `rewrite_measure` unless necessary:** Use atomic ops with accurate `reason` tags so patch stats remain informative.

### Canonical `reason` Tags
`octave_ghost`, `lh_bleed`, `voice_bounce`, `missed_ornament`, `spurious_split`, `grid_drift`, `staccato_truncation`, `slide_missed`, `double_stop`, `wrong_pitch`, `spurious_note`, `timing`, `articulation`, `other`.

## 4. Apply, Listen Back, and Inspect Stats

```bash
reedroll patch work/draft.json tune.patch.json \
  --out work/verified.json --musicxml work/verified.musicxml --strict-hash
reedroll stats examples/patches/*.patch.json --by accompaniment
```

## 5. Empirical Acoustic Failure-Mode Checklist

| Failure Mode | Typical Metadata | Diagnostic Check | Preferred Patch Op |
| :--- | :--- | :--- | :--- |
| **2nd-harmonic ghost** (`octave_ghost`) | `accompaniment=lh_bass_chords` | Run `--mode fundamental --numeric` down 1 octave (`m - 12`). If `fund(m-12) > 1.6 * fund(m)`, it is LH harmonic bleed. | `delete` with `expect` |
| **LH rest bleed** (`lh_bleed`) | `accompaniment=lh_bass_chords` | Low-energy blip near `midi_lo` during an audible RH pause in `x50` clip. | `delete` |
| **Ultra-short mordent / snap** (`missed_ornament`) | Any fast folk tune | Run `--mode hps --win 16 --hop 5 --numeric` over the 100 ms attack/mordent window. | `mordent` or `grace` |
| **Bow slide** (`slide_missed`) | `instrument=fiddle` | Hear pitch scoop in `x50` clip; brief energy in `m - 1` before `m`. | `grace` with `"slide": true` |
| **Wet-reed / bow split** (`spurious_split`) | `reed_tuning=wet_musette` or `fiddle` | Sustained single note shattered into repeated same-pitch fragments. | `merge_tie` |
| **Parallel-third voice bounce** (`voice_bounce`) | `texture=dyads_thirds` (Norteño, Cajun) | Two simultaneous RH reeds (3-4 st apart) appear in `--numeric` roll; monophonic Viterbi bounces between lower and upper voice. Transcribe the upper melody voice consistently. | `replace` / `merge_tie` |
| **Rubato bar drift** (`grid_drift`) | `tempo_feel=rubato` or `asymmetric` | Whole bar offset by a 16th or 8th relative to downbeat. | `bar_starts_s` anchor |
