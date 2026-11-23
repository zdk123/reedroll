# `reedroll` Stratified Transcription Corpus Tracker (Accordion / Free-Reed)

Tracks openly licensed (`CC0` / `CC BY`) accordion and free-reed recordings used to exercise `skills/reedroll-transcribe/SKILL.md`, accumulate typed `*.patch.json` data, and calibrate `reedroll draft` without overfitting.

**Statistical split rule:**
- Every stratum has a matched **Dev** / **Holdout** pair with **unique songs and unique performers/uploaders globally** across the entire Dev vs. Holdout split.
- **Within-track consistency check (optional, blinded):** For selected Dev tracks, reserve a second non-overlapping phrase (`phrase_b`) from the same recording to separate within-recording stability from across-performer generalization.
- Iterate on `reedroll draft` heuristics and `SKILL.md` using **Baseline + Dev** only.
- Keep **Holdout** locked until the final batch evaluation/calibration pass.

---

## Baseline (Already Completed — Solo Accordion / Bayan)

| Status | Tune Key | Split | Tradition | Instrument | Accompaniment | Source (License) | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :-: | :--- |
| `[x]` | `tatar_biyu` | baseline | Tatar dance | Bayan | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=r5SRsA4kLnE) | `0.56` | [tatar_biyu.patch.json](tatar_biyu.patch.json) (16) |
| `[x]` | `dalapolska` | baseline | Swedish polska | Accordion | `lh_bass_chords` | [Wikimedia (CC0)](https://commons.wikimedia.org/wiki/File:Dalapolska_-_SMV_-_SVA_BB_3559_08.wav) | `0.38` | [dalapolska.patch.json](dalapolska.patch.json) (22) |
| `[x]` | `moravac` | baseline | Serbian kolo | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=dy1fAzwGRrQ) | `0.71` | [moravac.patch.json](moravac.patch.json) (23) |
| `[x]` | `rebetiko` | baseline | Greek Rebetiko | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=FjVZQhFi7lM) | `0.87` | [rebetiko.patch.json](rebetiko.patch.json) (19) |

*(Note: `mountain_road` solo fiddle remains in `examples/patches/` as a separate non-accordion reference.)*

---

## Stage 1: Solo Accordion & Free-Reed (Vetted)

| Status | Stratum | Split | Title & Performer | Dur | URL (Verified CC BY) | Notes | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[x]` | 1. Norteño / Tejano | **dev** | *"Huapango el cansado"* — Luis Octavio De la Rocha Solís | 1:53 | https://www.youtube.com/watch?v=aDy1-n0pGUs | Solo diatonic 6/8 *huapango*, parallel thirds (`dyads_thirds`) | `0.43` | [norteno_huapango.patch.json](norteno_huapango.patch.json) (32) |
| `[ ]` | 1. Norteño / Tejano | **holdout** | *"El dificultoso" (Polka)* — Oscar Castillo | 1:19 | https://www.youtube.com/watch?v=LWtIILs8smc | Approved solo diatonic polka | — | — |
| `[x]` | 2. French Musette | **dev** | *"Java valse musette"* — Miroslaw Marks Repo | 1:20 | https://www.youtube.com/watch?v=N24bWYbyPow | Approved solo `wet_musette` 3/4 waltz | `0.47` | [french_musette.patch.json](french_musette.patch.json) (19) |
| `[ ]` | 2. French Musette | **holdout** | *"Sur mon Accordéon"* — René Grolier | 3:21 | https://www.youtube.com/watch?v=7lU7C4T3Gzs | Solo intro only (band enters later) | — | — |
| `[ ]` | 3. Klezmer / Romanian | **dev** | *"Bb Klezmer on the Accordion"* — Evan Perry-Giblin | 1:00 | https://www.youtube.com/watch?v=F1I1miI2qwY | Approved solo klezmer accordion (*freygish*) | — | — |
| `[ ]` | 3. Klezmer / Romanian | **holdout** | *"Banat Inspiration"* — Radu Zaplitnii | 6:08 | https://www.youtube.com/watch?v=h49n0jQDmPA | Use solo opening *doina* (backing band enters later) | — | — |
| `[ ]` | 4. Nordic / Diatonic | **dev** | *"Grinds Hans Jässpödspolska"* — Dan Rosen | 2:25 | https://www.youtube.com/watch?v=dPWnHd_G5YA | Approved solo asymmetric Nordic *polska* | — | — |
| `[ ]` | 4. Nordic / Diatonic | **holdout** | *"My Lord Cutts' Delight"* — Anahata | 3:10 | https://www.youtube.com/watch?v=ko6pY_5VD78 | Approved solo diatonic melodeon | — | — |
| `[ ]` | 5. Tango (Accordion) | **dev** | *"Libertango"* — Marco Lo Russo | 4:19 | https://www.youtube.com/watch?v=UeJ9zrJNvz4 | Low-res video, audio check needed | — | — |
| `[ ]` | 5. Tango (Accordion) | **holdout** | *"Pondicherry Tango"* — Official Maestro | 3:13 | https://www.youtube.com/watch?v=xzZxbiSXmi0 | Live performance with slight hiss | — | — |
| `[ ]` | 6. Tango (Bandoneón) | **dev** | *"Loro"* — Ramiro Boero | 3:40 | https://www.youtube.com/watch?v=CoOcVRwPjII | Approved solo bandoneón (needs holdout pair) | — | — |
| `[ ]` | 7. Ukrainian / Russian Bayan | **dev** | *Tatyana Hrytsay playing the bayan* — Stage Music Center | 0:33 | https://www.youtube.com/watch?v=goUKEBaYXeY | Approved solo bayan, light ornamentation (needs holdout pair) | — | — |

---

## Stage 2: Accompanied / Ensemble Accordion (Vetted)

| Status | Stratum | Split | Title & Performer | Dur | URL (Verified CC BY) | Notes | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[ ]` | 8. Balkan Odd Meter (7/8) | **dev** | *"Нешко Нешев - Ръченица"* (7/8) — Monp Ic | 3:25 | https://www.youtube.com/watch?v=oL23hVl0pus | Approved fast 7/8 Bulgarian *rachenitsa* w/ rhythm backing (needs holdout pair) | — | — |
| `[ ]` | 9. Jazz Accordion | **dev** | *"Anthropology"* — João Barradas | 0:44 | https://www.youtube.com/watch?v=2q0iHd7Yxtk | Accompanied bebop solo; has sheet music in video! | — | — |
| `[ ]` | 9. Jazz Accordion | **holdout** | *"French Cafe Jazz Solo"* — Soul of Sounds | 2:17 | https://www.youtube.com/watch?v=078YOlvxcnk | Maybe: loud punchy backing guitar | — | — |
| `[ ]` | 10. Brazilian Forró | **dev** | *"Forrozão Suá Sem Dó"* — Luizinho do Acordeon | 8:42 | https://www.youtube.com/watch?v=Af3AEDeo0WU | Use solo instrumental breaks (loud vocals elsewhere) | — | — |
| `[ ]` | 11. Russian Bayan (Accomp.) | **dev** | *"Утушка луговая"* — Сергей Косолобов | 3:30 | https://www.youtube.com/watch?v=NBky4SjWjko | Maybe: backing drumkit | — | — |
| `[ ]` | 12. Klezmer / Cajun Ensemble | **dev** | *"Czaket Sher"* — Simcha Klezmer Trio | 1:25 | https://www.youtube.com/watch?v=P4e8nSMmYLw | Acceptable: solo accordion line around `0:29` | — | — |
| `[ ]` | 12. Klezmer / Cajun Ensemble | **holdout** | *"Bonsoir Moreau"* — Ramsey Park Rounders | 3:57 | https://www.youtube.com/watch?v=YRNvz_ZT6fg | Jam recording with 2 accordions | — | — |
