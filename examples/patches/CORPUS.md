# `reedroll` Stratified Transcription Corpus Tracker

Tracks openly licensed (`CC0` / `CC BY`) recordings used to exercise `skills/reedroll-transcribe/SKILL.md`, accumulate typed `*.patch.json` data, and calibrate `reedroll draft` without overfitting.

**Statistical split rule:**
- Every new stratum has a matched **Dev** / **Holdout** pair from **distinct performers/uploaders** (zero uploader overlap globally between Dev and Holdout).
- Iterate on `reedroll draft` heuristics and `SKILL.md` using **Baseline + Dev** only.
- Keep **Holdout** locked until the final batch evaluation/calibration pass.

---

## Baseline (Already Completed)

| Status | Tune Key | Split | Tradition | Instrument | Accompaniment | Source (License) | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- | :-: | :--- |
| `[x]` | `tatar_biyu` | baseline | Tatar dance | Bayan | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=r5SRsA4kLnE) | `0.56` | [tatar_biyu.patch.json](tatar_biyu.patch.json) (16) |
| `[x]` | `dalapolska` | baseline | Swedish polska | Accordion | `lh_bass_chords` | [Wikimedia (CC0)](https://commons.wikimedia.org/wiki/File:Dalapolska_-_SMV_-_SVA_BB_3559_08.wav) | `0.38` | [dalapolska.patch.json](dalapolska.patch.json) (22) |
| `[x]` | `moravac` | baseline | Serbian kolo | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=dy1fAzwGRrQ) | `0.71` | [moravac.patch.json](moravac.patch.json) (23) |
| `[x]` | `mountain_road` | baseline | Irish reel | Fiddle | `none` | [YouTube (CC BY)](https://www.youtube.com/watch?v=vFkFuFpyY4I) | `0.76` | [mountain_road.patch.json](mountain_road.patch.json) (25) |
| `[x]` | `rebetiko` | baseline | Greek Rebetiko | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=FjVZQhFi7lM) | `0.87` | [rebetiko.patch.json](rebetiko.patch.json) (19) |

---

## Stage 1: Solo Accordion & Free-Reed (9 Matched Pairs = 18 Tunes)

| Status | Stratum | Split | Title & Performer | Dur | URL (Verified CC BY) | Key Acoustic Variable | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[ ]` | 1. Norteño / Tejano | **dev** | *"Huapango el cansado"* — Luis Octavio De la Rocha Solís | 1:53 | https://www.youtube.com/watch?v=aDy1-n0pGUs | Diatonic button box, 6/8 *huapango* | — | — |
| `[ ]` | 1. Norteño / Tejano | **holdout** | *"El dificultoso" (Polka)* — Oscar Castillo | 1:19 | https://www.youtube.com/watch?v=LWtIILs8smc | Diatonic button box, fast polka | — | — |
| `[ ]` | 2. Tango (Bandoneón) | **dev** | *"Inquietud"* — Carlos Pazo | 3:11 | https://www.youtube.com/watch?v=cv9Vzix5S0g | Solo bandoneón, rubato & staccato | — | — |
| `[ ]` | 2. Tango (Bandoneón) | **holdout** | *"Loro"* — Ramiro Boero | 3:40 | https://www.youtube.com/watch?v=CoOcVRwPjII | Solo bandoneón, syncopated phrasing | — | — |
| `[ ]` | 3. Tango (Accordion) | **dev** | *"Libertango"* — Marco Lo Russo | 4:19 | https://www.youtube.com/watch?v=UeJ9zrJNvz4 | Solo concert accordion tango | — | — |
| `[ ]` | 3. Tango (Accordion) | **holdout** | *"Pondicherry Tango"* — Official Maestro | 3:13 | https://www.youtube.com/watch?v=xzZxbiSXmi0 | Solo accordion tango phrasing | — | — |
| `[ ]` | 4. Jazz Accordion | **dev** | *"Anthropology"* — João Barradas | 0:44 | https://www.youtube.com/watch?v=2q0iHd7Yxtk | Dry-tuned fast chromatic bebop | — | — |
| `[ ]` | 4. Jazz Accordion | **holdout** | *"French Cafe Jazz Solo"* — Soul of Sounds | 2:17 | https://www.youtube.com/watch?v=078YOlvxcnk | Solo swing jazz accordion | — | — |
| `[ ]` | 5. French Musette | **dev** | *"Java valse musette"* — Miroslaw Marks Repo | 1:20 | https://www.youtube.com/watch?v=N24bWYbyPow | `reed_tuning=wet_musette` 3/4 waltz | — | — |
| `[ ]` | 5. French Musette | **holdout** | *"Sur mon Accordéon"* — René Grolier / Stars Musette | 3:21 | https://www.youtube.com/watch?v=7lU7C4T3Gzs | `reed_tuning=wet_musette` 3/4 waltz | — | — |
| `[ ]` | 6. Brazilian Forró | **dev** | *"Forrozão Suá Sem Dó"* — Luizinho do Acordeon | 8:42 | https://www.youtube.com/watch?v=Af3AEDeo0WU | Syncopated *sanfona* solo | — | — |
| `[ ]` | 6. Brazilian Forró | **holdout** | *"Aurélio do Acordeon - Solo"* — Planeta Talimã | 5:34 | https://www.youtube.com/watch?v=z88MPgT9GL0 | Syncopated *forró* accordion solo | — | — |
| `[ ]` | 7. Russian / Ukrainian Bayan | **dev** | *"Утушка луговая"* — Сергей Косолобов | 3:30 | https://www.youtube.com/watch?v=NBky4SjWjko | Solo chromatic bayan | — | — |
| `[ ]` | 7. Russian / Ukrainian Bayan | **holdout** | *Tatyana Hrytsay playing the bayan* — Stage Music Center | 0:33 | https://www.youtube.com/watch?v=goUKEBaYXeY | Solo chromatic bayan | — | — |
| `[ ]` | 8. Klezmer / Romanian | **dev** | *"Bb Klezmer on the Accordion"* — Evan Perry-Giblin | 1:00 | https://www.youtube.com/watch?v=F1I1miI2qwY | Solo klezmer accordion (*freygish*) | — | — |
| `[ ]` | 8. Klezmer / Romanian | **holdout** | *"Banat Inspiration"* — Radu Zaplitnii | 6:08 | https://www.youtube.com/watch?v=h49n0jQDmPA | Romanian/Moldovan runs | — | — |
| `[ ]` | 9. Nordic / Diatonic | **dev** | *"Grinds Hans Jässpödspolska"* — Dan Rosen | 2:25 | https://www.youtube.com/watch?v=dPWnHd_G5YA | Asymmetric Nordic *polska* | — | — |
| `[ ]` | 9. Nordic / Diatonic | **holdout** | *"My Lord Cutts' Delight"* — Anahata | 3:10 | https://www.youtube.com/watch?v=ko6pY_5VD78 | Diatonic melodeon push-pull | — | — |

---

## Stage 2: Non-Accordion Soloists & Ensemble Accompaniment (4 Matched Pairs = 8 Tunes)

| Status | Stratum | Split | Title & Performer | Dur | URL (Verified CC BY) | Key Acoustic Variable | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[ ]` | 10. Nordic Fiddle | **dev** | *"Halling on the cliff"* — Emelie Waldken | 2:22 | https://www.youtube.com/watch?v=ZGwXfMVPWaw | Solo Nordic fiddle, slides & double-stops | — | — |
| `[ ]` | 10. Nordic Fiddle | **holdout** | *Arne M. Sølvberg (Norwegian fiddle)* — Kristof Asbot | 3:43 | https://www.youtube.com/watch?v=E-V91Cz-30Q | Solo Norwegian fiddle | — | — |
| `[ ]` | 11. Klezmer Clarinet | **dev** | *"Zefki" (clarinet + piano)* — Gilad Harel | 1:49 | https://www.youtube.com/watch?v=cmNI6jiMKik | Clarinet *krekhts* & pitch bends | — | — |
| `[ ]` | 11. Klezmer Clarinet | **holdout** | *"Rabbi Chajim Tanz"* — Gennady Potaschnik | 5:43 | https://www.youtube.com/watch?v=CnPmemHfX94 | Solo/accompanied klezmer clarinet | — | — |
| `[ ]` | 12. Cajun Ensemble | **dev** | *"Tit Galop pour Mamou"* — Pays d'en Haut | 4:14 | https://www.youtube.com/watch?v=AFUl28YWVV4 | `accompaniment=ensemble` (Cajun band) | — | — |
| `[ ]` | 12. Cajun Ensemble | **holdout** | *"Bonsoir Moreau"* — Ramsey Park Rounders | 3:57 | https://www.youtube.com/watch?v=YRNvz_ZT6fg | `accompaniment=ensemble` (Cajun band) | — | — |
| `[ ]` | 13. Tango / Klezmer Ensemble | **dev** | *"Quejas de bandoneón"* — Tango Masivo | 2:32 | https://www.youtube.com/watch?v=9eSrGOVTMog | Multi-instrument tango ensemble | — | — |
| `[ ]` | 13. Tango / Klezmer Ensemble | **holdout** | *"Czaket Sher"* — Simcha Klezmer Trio | 1:25 | https://www.youtube.com/watch?v=P4e8nSMmYLw | Multi-instrument klezmer trio | — | — |
