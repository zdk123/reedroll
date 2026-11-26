---
name: reedroll-transcribe
description: Workflow for drafting folk transcriptions with reedroll, checking disputed ornaments by ear and pitch roll, and saving cleanup edits as patch files.
---

# `reedroll-transcribe` Workflow

Start from an automated `reedroll draft` instead of hand-editing raw MusicXML. Keep every fix in one flat `*.patch.json` file (don't stack patch layers across draft versions), and save the patched score JSON alongside it if you plan to diff later.

## 0. Optional: Check a Reference Score First

For standard traditional tunes or published arrangements, check for a rough skeleton before guessing meter, key, or phrase boundaries:
- **Irish / Scottish / British Isles:** The Session (`thesession.org`, ABC notation)
- **Nordic:** FolkWiki (`folkwiki.se`, ABC notation)
- **General / Jazz / Musette / Balkan:** MuseScore (`musescore.com`), IMSLP, or local sheet-music scans

Use reference scores only to check meter, key signature, phrase downbeats, and the lowest melody note (`--lo`). Don't copy ornaments or phrasing from a generic chart. Players transpose and vary tunes constantly, so verify every note against the recording and pitch roll.

## 1. Check Tuning and Generate the Draft

Pick a `--profile` matching the lead instrument (`accordion`, `fiddle`, `lofi`, or `default`), and set `--lo` to the lowest note of the melody so left-hand chords stay below the scan window. For modal tunes or heavy Stradella chords, add `--scale` (e.g. `minor_pentatonic`, `hijaz`, `dorian`) and `--suppress-bleed`:

```bash
reedroll tune recording.mp3 --start 0 --dur 20
reedroll draft recording.mp3 \
  --start 11.02 --dur 2.80 --bpm 171.4 --time 2/4 --key Gm --scale minor_pentatonic \
  --suppress-bleed --measures 4 --lo B4 --hi C6 --profile accordion --auto-tune \
  --out work/draft.json --musicxml work/draft.musicxml
```

If `--bpm` is omitted, `reedroll draft` estimates tempo from note onsets and prints it to stderr. Double-check it against the audio, since fast 16th-note runs can trigger half- or double-time guesses. Always pass `--bpm` in quarter-notes per minute (matching MusicXML `<sound tempo>`), even in compound meters like `6/8`.

To check any draft or patched score side-by-side against the pitch roll and original audio:

```bash
PYTHONPATH=src uv run --with pillow \
  python3 tools/render_review.py --audio recording.mp3 --draft work/draft.json --out work/review.mp4
```

## 2. Export Slow Clips and Inspect Disputed Spots

Export normal and 50% slowed clips for listening, and render `work/draft.musicxml` (e.g. in MuseScore) to compare by ear:

```bash
reedroll clip recording.mp3 --start 11.02 --dur 2.80 --out work/ref --speeds 1.0,0.5
```

Zoom into disputed bars with both `hps` (clean melody) and `fundamental` (checks whether a high note is a real reed or a 2nd-harmonic ghost from an octave below):

```bash
reedroll roll recording.mp3 --start 11.70 --dur 0.45 --lo B4 --hi C6 \
  --mode hps --win 16 --hop 10 --auto-tune --numeric
reedroll roll recording.mp3 --start 13.00 --dur 0.50 --lo Bb4 --hi C6 \
  --mode fundamental --win 20 --hop 10 --auto-tune --numeric
```

## 3. Write a Cleanup `*.patch.json`

Fill in `meta` so `reedroll stats --by <field>` can group edits by instrument, accompaniment, or style:

```json
{
  "schema_version": 1,
  "draft_version": "0.3.0",
  "draft_sha256": "<sha256 printed by reedroll draft>",
  "meta": {
    "tune": "tatar_biyu",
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

### Patch Rules (`reedroll patch`)
- **Timing anchors:** If rubato shifts a whole bar, set `"bar_starts_s": [...]` or `"phase_offset_s": 0.04` and re-run `reedroll draft --bar-starts ...` instead of replacing every note by hand.
- **Phase 1 span ops (disjoint):** `delete`, `replace`, `insert` (target must be rest), `mordent`, `merge_tie`. Overlapping spans raise `PatchConflictError`.
- **Phase 2 decorations:** `grace` (`pitches: []` removes a grace), `articulate` (`staccato`, `slide`), and `tag_ornament` (`id`, `measure`, `beat`, `dur_beats`, `kind` for 2-staff export). Point decorations must land on a note onset after Phase 1.
- **Avoid `rewrite_measure` unless needed:** Smaller ops with clear `reason` tags make `reedroll stats` far more useful.

### Canonical `reason` Tags
`octave_ghost`, `lh_bleed`, `voice_bounce`, `missed_ornament`, `spurious_split`, `grid_drift`, `staccato_truncation`, `slide_missed`, `double_stop`, `wrong_pitch`, `spurious_note`, `timing`, `articulation`, `other`.

## 4. Apply, Export, and Check Stats

```bash
reedroll patch work/draft.json tune.patch.json \
  --out work/verified.json --musicxml work/verified.musicxml --strict-hash
reedroll export work/verified.json --two-staff --auto-tag --musicxml work/verified_2staff.musicxml
reedroll stats examples/patches/*.patch.json --by accompaniment
```

## 5. Common Failure Modes

| Failure Mode | Typical Metadata | How to Check | Preferred Patch Op |
| :--- | :--- | :--- | :--- |
| **2nd-harmonic ghost** (`octave_ghost`) | `accompaniment=lh_bass_chords` | Run `--mode fundamental --numeric` an octave down (`m - 12`). If `fund(m-12) > 1.6 * fund(m)`, it is LH bleed. | `delete` with `expect` |
| **LH rest bleed** (`lh_bleed`) | `accompaniment=lh_bass_chords` | Quiet blip near `midi_lo` during an audible RH pause in the `x50` clip. | `delete` |
| **Ultra-short mordent / snap** (`missed_ornament`) | Any fast folk tune | Run `--mode hps --win 16 --hop 5 --numeric` over the 100 ms attack window. | `mordent` or `grace` |
| **Bow slide** (`slide_missed`) | `instrument=fiddle` | Hear pitch scoop in the `x50` clip; brief energy in `m - 1` right before `m`. | `grace` with `"slide": true` |
| **Wet-reed / bow split** (`spurious_split`) | `reed_tuning=wet_musette` or `fiddle` | Sustained single note broken into repeated same-pitch fragments. | `merge_tie` |
| **Parallel-third voice bounce** (`voice_bounce`) | `texture=dyads_thirds` (Norteño, Cajun) | Two RH reeds (3-4 st apart) show up in `--numeric`; monophonic tracking bounces between them. Follow the upper voice. | `replace` / `merge_tie` |
| **Rubato bar drift** (`grid_drift`) | `tempo_feel=rubato` or `asymmetric` | Whole bar sits a 16th or 8th off the downbeat. | `bar_starts_s` anchor |
