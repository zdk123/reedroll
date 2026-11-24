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
| `[x]` | `tatar_biyu` | baseline | Tatar dance | Bayan | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=r5SRsA4kLnE) | `0.51` | [tatar_biyu.patch.json](tatar_biyu.patch.json) (14) |
| `[x]` | `dalapolska` | baseline | Swedish polska | Accordion | `lh_bass_chords` | [Wikimedia (CC0)](https://commons.wikimedia.org/wiki/File:Dalapolska_-_SMV_-_SVA_BB_3559_08.wav) | `0.41` | [dalapolska.patch.json](dalapolska.patch.json) (21) |
| `[x]` | `moravac` | baseline | Serbian kolo | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=dy1fAzwGRrQ) | `0.67` | [moravac.patch.json](moravac.patch.json) (20) |
| `[x]` | `rebetiko` | baseline | Greek Rebetiko | Accordion | `lh_bass_chords` | [YouTube (CC BY)](https://www.youtube.com/watch?v=FjVZQhFi7lM) | `0.87` | [rebetiko.patch.json](rebetiko.patch.json) (16) |

*(Note: `mountain_road` solo fiddle remains in `examples/patches/` as a separate non-accordion reference.)*

---

## Stage 1: Solo Living-Room Accordion & Free-Reed (Ear-Vetted)

| Status | Stratum | Split | Title & Performer | Dur | URL / Source (License) | Notes | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[x]` | 1. Norteño / Tejano | **dev** | *"Huapango el cansado"* — Luis Octavio De la Rocha Solís | 1:53 | https://www.youtube.com/watch?v=aDy1-n0pGUs | Solo diatonic 6/8 *huapango*, parallel thirds (`dyads_thirds`) | `0.45` | [norteno_huapango.patch.json](norteno_huapango.patch.json) (33) |
| `[ ]` | 1. Norteño / Tejano | **holdout** | *"El dificultoso" (Polka)* — Oscar Castillo | 1:19 | https://www.youtube.com/watch?v=LWtIILs8smc | Approved solo diatonic polka | — | — |
| `[x]` | 2. French Musette | **dev** | *"Java valse musette"* — Miroslaw Marks Repo | 1:20 | https://www.youtube.com/watch?v=N24bWYbyPow | Solo `wet_musette` 3/4 waltz (fixed Bar 3 ornaments & D5 end) | `0.54` | [french_musette.patch.json](french_musette.patch.json) (17) |
| `[ ]` | 2. French Musette | **holdout** | *"Sur mon Accordéon"* — René Grolier | 3:21 | https://www.youtube.com/watch?v=7lU7C4T3Gzs | Solo intro only (band enters later) | — | — |
| `[x]` | 3. Alpine *Steirische* | **dev** | *"Rehragout"* — Schnefsky! | 1:40 | https://www.youtube.com/watch?v=430kIrJogkM | Solo room Steirische Harmonika (`dyads_thirds` + `wet_musette`) | `0.33` | [steirische_rehragout.patch.json](steirische_rehragout.patch.json) (22) |
| `[ ]` | 3. Alpine *Steirische* | **holdout** | *"Auf der Streif GCFB"* — Tom Z. | 2:46 | https://www.youtube.com/watch?v=j2399KBQSAw | Ear-vetted solo room Steirische Harmonika | — | — |
| `[ ]` | 4. Russian *Garmon* | **dev** | *"Очень веселый наигрыш на гармони"* — nikolay novikov | 1:32 | https://www.youtube.com/watch?v=Dd7KOI-0Pdo | Ear-vetted solo room Russian garmon, fast runs | — | — |
| `[ ]` | 4. Russian *Garmon* | **holdout** | *"Яблочко"* — Сергей Алексеев | 1:40 | https://www.youtube.com/watch?v=IeaEPDXUoqk | Ear-vetted solo room Russian garmon, crisp & fast | — | — |
| `[x]` | 5. Balkan Solo / Mixed Meter | **dev** | *"Moj Golube"* — User recording (local, CC license TBD) | 0:51 | Local (`moj_golube.mp3`) | Solo room accordion, `6/4` (`120 BPM`), LH chord overlap | `0.32` | [moj_golube.patch.json](moj_golube.patch.json) (21) |
| `[ ]` | 5. Balkan Solo / Mixed Meter | **holdout** | *"vlasko kolo"* — mihimusiker | 1:10 | https://www.youtube.com/watch?v=d7-aTCuBESg | Ear-vetted solo room Vlach *kolo*, blazing fast | — | — |
| `[ ]` | 6. Klezmer / Romanian | **dev** | *"Bb Klezmer on the Accordion"* — Evan Perry-Giblin | 1:00 | https://www.youtube.com/watch?v=F1I1miI2qwY | Approved solo klezmer accordion (*freygish*) | — | — |
| `[ ]` | 6. Klezmer / Romanian | **holdout** | *"Banat Inspiration"* — Radu Zaplitnii | 6:08 | https://www.youtube.com/watch?v=h49n0jQDmPA | Use solo opening *doina* (backing band enters later) | — | — |
| `[x]` | 7. Irish Box / Concertina | **dev** | *"The Wind That Shakes The Barley"* — Celtobox | 1:05 | https://www.youtube.com/watch?v=njeGP4vTXNM | Solo room Irish B/C button box (`4/4` D major reel) | `0.71` | [irish_box.patch.json](irish_box.patch.json) (13) |
| `[ ]` | 7. Irish Box / Concertina | **holdout** | *"Air Like Wine / Half of Shandy"* — Sid Goldsmith | 4:16 | https://www.youtube.com/watch?v=qznT_CpLccY | Ear-vetted studio-clean solo English concertina | — | — |
| `[x]` | 8. Scottish / English | **dev** | *"Flowers of Edinburgh"* — Jackson Parodi | 2:09 | https://www.youtube.com/watch?v=rStompVZZAc | Solo room Scottish accordion reel (`4/4` G major, `123.1 BPM`) | `0.47` | [scottish_reel.patch.json](scottish_reel.patch.json) (12) |
| `[ ]` | 8. Scottish / English | **holdout** | *"My Lord Cutts' Delight"* — Anahata | 3:10 | https://www.youtube.com/watch?v=ko6pY_5VD78 | Approved solo diatonic melodeon | — | — |
| `[ ]` | 9. Nordic / French Diatonic | **dev** | *"Grinds Hans Jässpödspolska"* — Dan Rosen | 2:25 | https://www.youtube.com/watch?v=dPWnHd_G5YA | Approved solo asymmetric Nordic *polska* | — | — |
| `[ ]` | 9. Nordic / French Diatonic | **holdout** | *"Nadiejda"* — SuperDiatonic | 1:34 | https://www.youtube.com/watch?v=DHr_4w1mFsA | Ear-vetted solo room French diatonic waltz/mazurka | — | — |
| `[ ]` | 10. Italian *Organetto* / *Vallenato* | **dev** | *"QUADRIGLIA POPOLARE"* — Cristian Ruggieri | 1:20 | https://www.youtube.com/watch?v=FScjdCUFrRg | Ear-vetted solo room Italian organetto, 6/8 tarantella | — | — |
| `[ ]` | 10. Italian *Organetto* / *Vallenato* | **holdout** | *"Amiga Mia"* — Elias Rafael Paez Marin | 0:45 | https://www.youtube.com/watch?v=4IRDhFjyML8 | Ear-vetted solo room Colombian/Venezuelan vallenato | — | — |
| `[ ]` | 11. Tango / Bandoneón | **dev** | *"Loro"* — Ramiro Boero | 3:40 | https://www.youtube.com/watch?v=CoOcVRwPjII | Approved solo bandoneón | — | — |
| `[ ]` | 11. Tango / Bandoneón | **holdout** | *"Libertango"* — Marco Lo Russo | 4:19 | https://www.youtube.com/watch?v=UeJ9zrJNvz4 | Solo concert accordion (low-res video, audio check needed) | — | — |
| `[ ]` | 12. Ukrainian Bayan | **dev** | *Tatyana Hrytsay playing the bayan* — Stage Music Center | 0:33 | https://www.youtube.com/watch?v=goUKEBaYXeY | Approved solo bayan, light ornamentation (pairs w/ Tatar baseline) | — | — |

---

## Stage 2: Percussion-Backed & Ensemble Accordion (Ear-Vetted)

| Status | Stratum | Split | Title & Performer | Dur | URL (Verified CC BY) | Notes | Untouched F1 | Patch |
| :-: | :--- | :--- | :--- | :-: | :--- | :--- | :-: | :--- |
| `[ ]` | 13. Balkan 7/8 & Caucasian Garmon | **dev** | *"Нешко Нешев - Ръченица"* (7/8) — Monp Ic | 3:25 | https://www.youtube.com/watch?v=oL23hVl0pus | Approved fast 7/8 Bulgarian *rachenitsa* w/ rhythm backing | — | — |
| `[ ]` | 13. Balkan 7/8 & Caucasian Garmon | **holdout** | *"Наиб Алияров Соло на Гармоне"* — Казик Акимов | 2:27 | https://www.youtube.com/watch?v=uXj740pxB_E | Ear-vetted virtuosic Caucasian garmon + *baraban* drum | — | — |
| `[ ]` | 14. Basque *Trikitixa* & *Forró* | **dev** | *"B2062 FANDANGOA"* — Soinuenea Fundazioa | 0:38 | https://www.youtube.com/watch?v=_KrGNCruQas | Ear-vetted fast Basque *trikitixa* + *pandero* tambourine | — | — |
| `[ ]` | 14. Basque *Trikitixa* & *Forró* | **holdout** | *"Forrozão Suá Sem Dó"* — Luizinho do Acordeon | 8:42 | https://www.youtube.com/watch?v=Af3AEDeo0WU | Use solo instrumental breaks (loud vocals elsewhere) | — | — |
| `[ ]` | 15. Jazz & Klezmer Ensemble | **dev** | *"Anthropology"* — João Barradas | 0:44 | https://www.youtube.com/watch?v=2q0iHd7Yxtk | Accompanied bebop solo; has sheet music in video | — | — |
| `[ ]` | 15. Jazz & Klezmer Ensemble | **holdout** | *"Czaket Sher"* — Simcha Klezmer Trio | 1:25 | https://www.youtube.com/watch?v=P4e8nSMmYLw | Solo accordion line around `0:29` | — | — |
