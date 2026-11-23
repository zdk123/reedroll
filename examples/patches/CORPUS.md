# `reedroll` Stratified Transcription Corpus Tracker (Accordion / Free-Reed)

Tracks openly licensed (`CC0` / `CC BY`) accordion and free-reed recordings used to exercise `skills/reedroll-transcribe/SKILL.md`, accumulate typed `*.patch.json` data, and calibrate `reedroll draft` without overfitting.

**Statistical split rule:**
- Every stratum has a matched **Dev** / **Holdout** pair with **unique songs and unique performers/uploaders globally** across the entire Dev vs. Holdout split.
- **Within-track consistency check (optional, blinded):** For selected Dev tracks, reserve a second non-overlapping phrase (`phrase_b`) from the same recording to separate within-recording stability from across-performer generalization.
- Iterate on `reedroll draft` heuristics and `SKILL.md` using **Baseline + Dev** only.
- Keep **Holdout** locked until the final batch evaluation/calibration pass.

---

## Baseline (Already Completed — Accordion / Bayan)

| Status | Tune Key | Split | Tradition | Instrument | Accompaniment | Source (License) | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :-: | :--- |
| `[x]` | `tatar_biyu` | baseline | Tatar dance | Bayan | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=r5SRsA4kLnE) | `0.56` | [tatar_biyu.patch.json](tatar_biyu.patch.json) (16) |
| `[x]` | `dalapolska` | baseline | Swedish polska | Accordion | `lh_bass_chords` | [Wikimedia (CC0)](https://commons.wikimedia.org/wiki/File:Dalapolska_-_SMV_-_SVA_BB_3559_08.wav) | `0.38` | [dalapolska.patch.json](dalapolska.patch.json) (22) |
| `[x]` | `moravac` | baseline | Serbian kolo | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=dy1fAzwGRrQ) | `0.71` | [moravac.patch.json](moravac.patch.json) (23) |
| `[x]` | `rebetiko` | baseline | Greek Rebetiko | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=FjVZQhFi7lM) | `0.87` | [rebetiko.patch.json](rebetiko.patch.json) (19) |

*(Note: `mountain_road` solo fiddle remains in `examples/patches/` as a separate non-accordion reference.)*

---

## Stage 1: Solo Accordion & Free-Reed (11 Matched Pairs = 22 Tunes)

| Status | Stratum | Split | Title & Performer | Dur | URL (Verified CC BY) | Key Acoustic Variable | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[x]` | 1. Norteño / Tejano | **dev** | *"Huapango el cansado"* — Luis Octavio De la Rocha Solís | 1:53 | https://www.youtube.com/watch?v=aDy1-n0pGUs | Diatonic button box, 6/8 *huapango* (`dyads_thirds`) | `0.43` | [norteno_huapango.patch.json](norteno_huapango.patch.json) (32) |
| `[ ]` | 1. Norteño / Tejano | **holdout** | *"El dificultoso" (Polka)* — Oscar Castillo | 1:19 | https://www.youtube.com/watch?v=LWtIILs8smc | Diatonic button box, fast polka | — | — |
| `[ ]` | 2. Balkan Odd Meter (7/8) | **dev** | *"Markovsko Horo"* — Oren Stone | 4:09 | https://www.youtube.com/watch?v=fHqz3nOAjuM | Bulgarian odd-meter solo accordion | — | — |
| `[ ]` | 2. Balkan Odd Meter (7/8) | **holdout** | *"Кърджалийско хоро"* — gerganof | 5:13 | https://www.youtube.com/watch?v=8zcsbklMAck | Bulgarian odd-meter solo accordion | — | — |
| `[ ]` | 3. Balkan Odd Meter (5/8, 9/8) | **dev** | *"Pajdusko Moderno"* (5/8) — Vasco Beleski | 6:34 | https://www.youtube.com/watch?v=DPfE0nkqyMM | Macedonian 5/8 *paidushko* accordion | — | — |
| `[ ]` | 3. Balkan Odd Meter (5/8, 9/8) | **holdout** | *"Zvqra - 3 variacii za sola"* — Krasimir | 3:21 | https://www.youtube.com/watch?v=vhrpjzgnxqI | Bulgarian solo accordion improvisations | — | — |
| `[ ]` | 4. Tango (Bandoneón) | **dev** | *"Inquietud"* — Carlos Pazo | 3:11 | https://www.youtube.com/watch?v=cv9Vzix5S0g | Solo bandoneón, rubato & staccato | — | — |
| `[ ]` | 4. Tango (Bandoneón) | **holdout** | *"Loro"* — Ramiro Boero | 3:40 | https://www.youtube.com/watch?v=CoOcVRwPjII | Solo bandoneón, syncopated phrasing | — | — |
| `[ ]` | 5. Tango (Accordion) | **dev** | *"Libertango"* — Marco Lo Russo | 4:19 | https://www.youtube.com/watch?v=UeJ9zrJNvz4 | Solo concert accordion tango | — | — |
| `[ ]` | 5. Tango (Accordion) | **holdout** | *"Pondicherry Tango"* — Official Maestro | 3:13 | https://www.youtube.com/watch?v=xzZxbiSXmi0 | Solo accordion tango phrasing | — | — |
| `[ ]` | 6. Jazz Accordion | **dev** | *"Anthropology"* — João Barradas | 0:44 | https://www.youtube.com/watch?v=2q0iHd7Yxtk | Dry-tuned fast chromatic bebop | — | — |
| `[ ]` | 6. Jazz Accordion | **holdout** | *"French Cafe Jazz Solo"* — Soul of Sounds | 2:17 | https://www.youtube.com/watch?v=078YOlvxcnk | Solo swing jazz accordion | — | — |
| `[ ]` | 7. French Musette | **dev** | *"Java valse musette"* — Miroslaw Marks Repo | 1:20 | https://www.youtube.com/watch?v=N24bWYbyPow | `reed_tuning=wet_musette` 3/4 waltz | — | — |
| `[ ]` | 7. French Musette | **holdout** | *"Sur mon Accordéon"* — René Grolier / Stars Musette | 3:21 | https://www.youtube.com/watch?v=7lU7C4T3Gzs | `reed_tuning=wet_musette` 3/4 waltz | — | — |
| `[ ]` | 8. Brazilian Forró | **dev** | *"Forrozão Suá Sem Dó"* — Luizinho do Acordeon | 8:42 | https://www.youtube.com/watch?v=Af3AEDeo0WU | Syncopated *sanfona* solo | — | — |
| `[ ]` | 8. Brazilian Forró | **holdout** | *"Volta Comigo bb"* — Pedrão Sanfoneiro | 2:51 | https://www.youtube.com/watch?v=l8c00Sxt448 | Syncopated *sanfona* solo | — | — |
| `[ ]` | 9. Russian / Ukrainian Bayan | **dev** | *"Утушка луговая"* — Сергей Косолобов | 3:30 | https://www.youtube.com/watch?v=NBky4SjWjko | Solo chromatic bayan | — | — |
| `[ ]` | 9. Russian / Ukrainian Bayan | **holdout** | *Tatyana Hrytsay playing the bayan* — Stage Music Center | 0:33 | https://www.youtube.com/watch?v=goUKEBaYXeY | Solo chromatic bayan | — | — |
| `[ ]` | 10. Klezmer / Romanian | **dev** | *"Bb Klezmer on the Accordion"* — Evan Perry-Giblin | 1:00 | https://www.youtube.com/watch?v=F1I1miI2qwY | Solo klezmer accordion (*freygish*) | — | — |
| `[ ]` | 10. Klezmer / Romanian | **holdout** | *"Banat Inspiration"* — Radu Zaplitnii | 6:08 | https://www.youtube.com/watch?v=h49n0jQDmPA | Romanian/Moldovan accordion runs | — | — |
| `[ ]` | 11. Nordic / Diatonic | **dev** | *"Grinds Hans Jässpödspolska"* — Dan Rosen | 2:25 | https://www.youtube.com/watch?v=dPWnHd_G5YA | Asymmetric Nordic *polska* | — | — |
| `[ ]` | 11. Nordic / Diatonic | **holdout** | *"My Lord Cutts' Delight"* — Anahata | 3:10 | https://www.youtube.com/watch?v=ko6pY_5VD78 | Diatonic melodeon push-pull | — | — |

---

## Stage 2: Accompanied / Ensemble Accordion (3 Matched Pairs = 6 Tunes)

| Status | Stratum | Split | Title & Performer | Dur | URL (Verified CC BY) | Key Acoustic Variable | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[ ]` | 12. Balkan Odd Meter Ensemble (11/8, 7/8) | **dev** | *"Gankino Horo"* (11/8) — Kit und Klampfe | 2:58 | https://www.youtube.com/watch?v=DOTQIgH66yQ | 11/8 (`2+2+3+2+2`) Balkan ensemble | — | — |
| `[ ]` | 12. Balkan Odd Meter Ensemble (11/8, 7/8) | **holdout** | *"Černevska Râčenica"* (7/8) — Ezra Rudel Ensemble | 4:59 | https://www.youtube.com/watch?v=15GWLyWRHuw | 7/8 (`2+2+3`) Balkan ensemble | — | — |
| `[ ]` | 13. Cajun Ensemble | **dev** | *"Tit Galop pour Mamou"* — Pays d'en Haut | 4:14 | https://www.youtube.com/watch?v=AFUl28YWVV4 | `accompaniment=ensemble` (Cajun band) | — | — |
| `[ ]` | 13. Cajun Ensemble | **holdout** | *"Bonsoir Moreau"* — Ramsey Park Rounders | 3:57 | https://www.youtube.com/watch?v=YRNvz_ZT6fg | `accompaniment=ensemble` (Cajun band) | — | — |
| `[ ]` | 14. Tango / Klezmer Ensemble | **dev** | *"Quejas de bandoneón"* — Tango Masivo | 2:32 | https://www.youtube.com/watch?v=9eSrGOVTMog | Multi-instrument tango ensemble | — | — |
| `[ ]` | 14. Tango / Klezmer Ensemble | **holdout** | *"Czaket Sher"* — Simcha Klezmer Trio | 1:25 | https://www.youtube.com/watch?v=P4e8nSMmYLw | Multi-instrument klezmer trio | — | — |
