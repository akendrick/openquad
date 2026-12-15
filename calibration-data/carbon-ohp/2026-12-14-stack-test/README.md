# Stack test: should sandwiched negatives be duplicates?

Two films, stacked in register for one exposure, comparing on one print (carbon, orange):

- **A** single negative (clear film over it)
- **B** duplicates: both films steps 0-30
- **C** highlight boost: film 1 steps 0-30, film 2 steps 0-15, blend 2 steps
- **D** split: film 1 steps 0-15, film 2 steps 15-30, blend 2 steps

Made with `openquad stack-test --process carbon-orange-letter.oqproc --photo PHOTO`; the process
curve is the uncalibrated v0 (straight). The films aren't kept here: they carry a personal photo.

- 2026-12-14 13:54: both films printed on the ET-2900, jobs 3199 (film 1) and 3200 (film 2),
  300 ppi (100%), Letter, `MediaType=photographic-high-gloss`, `cupsPrintQuality=High`, on the
  film the owner loaded (brand not recorded).
- Contact print: not made yet. To record: exposure, light steps separated from paper white in
  A-D, any bend near step 15 in C and D, and which photo is sharpest.

## First contact print (2026-12-14)

`strips-wet-phone-photo.jpg`: phone photo of the print while still wet, cropped to the strips.
Uneven light and glare (worst at the dark end of C), so L\* is approximate and only good for
comparing strips. Measured by step, median of each patch; exposure and film brand not recorded.

| Strip | L\* at step 0 | White until | Still separating at | L\* at step 15 |
| --- | --- | --- | --- | --- |
| A single | 80 (border: 92-96) | never reaches paper white | ~23 | 35 |
| B duplicates | 93 | step 8 | ~28 | 48 |
| C boost | 90 | step 5 | ~17 (glare beyond) | 30 |
| D split | 93 | step 15 | ~29 | 94 |

**The owner picked B (duplicates) as the best range, and the readings agree:** it reaches paper
white and separates about 20 steps after it, against 12 for C and 14 for D. A separates more
steps but never gets to white.

- One orange film doesn't hold back enough light at this exposure; two do.
- Blocking falls off steeply as ink drops from full (A loses about 30 L\* by step 6), so C ran
  out of density in the light mid-tones. The highlight boost stops adding ink too early.
- B blocks more than needed in steps 0-8: those tones are all white until a stack curve spreads
  them out.
- Film 2 alone (D, step 15, one film's full ink) reads 94; film 1 alone (A, step 0) reads 80 for
  the same ink. Unexplained: the two films may hold different ink, or exposure was uneven.

Not settled: sharpness, and the L\* figures themselves, which need a scan of the dry print.

## Calibrating the duplicates

- 2026-12-14 15:11: the process chart as two duplicate films, orange through the v0 curve, printed
  on the ET-2900, jobs 3201 (film 1) and 3202 (film 2), same settings as the stack test. Made from
  `openquad target --kind chart-photo`, then `openquad negative --stack duplicates --registration`,
  with a label added in the safe edge ("OpenQuad stack chart, 2 duplicates, ... p1").
- Contact print: not made yet. Use the stack test's exposure, then read the scan into a stack curve.

## Larger B and C (2026-12-14)

The owner found the clear F easiest to line up, so targets are now cut clear on every film. B
and C reprinted larger to judge range and sharpness: `stack-test --stack duplicates --stack boost
--no-single --width 8.66 --photo PHOTO`, 8.69 x 6.36 in, photos about 4 in wide.

- 2026-12-14 17:27: both films printed on the ET-2900 (turned to fit Letter), jobs 3203 (film 1)
  and 3204 (film 2), same settings as before.
- Contact print made and dried. Scanned on the ET-2900 (eSCL, 300 dpi, Photo intent; the
  scanner is now at 192.168.2.237). The full scan holds the photo, so it is kept outside the
  repo; `BC-large-wedges-scan.jpg` is the wedges only. Exposure and film brand not recorded.

L\* by step, median of a small box in each patch (paper reads 86 in this scan):

| Strip | 0 | 2 | 4 | 5 | 6 | 8 | 10 | 12 | 14 | 16 | 18 | 20 | 22 | 24 | 26 | 28 | 30 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B duplicates | 86 | 89 | 92 | 86 | 80 | 70 | 59 | 47 | 52 | 38 | 37 | 37 | 30 | 29 | 29 | 30 | 22 |
| C boost | 91 | 89 | 82 | 82 | 75 | 47 | 39 | 36 | 34 | 37 | 24 | 42 | 24 | 23 | 26 | 28 | 27 |

The sheet dried cockled, so the scan has diagonal shading bands; single readings can be off by
5 L\* or more (C step 20 reads 42 inside a light band). The trend is clear all the same:

- **B again has the better range.** White to step 4, then an even fall through steps 5-15 (86
  to 44), still separating to about step 22 (~18 steps).
- **C drops too fast.** White to step 2, then 75 to 41 in steps 6-9, and steps 10-30 sit within
  about 15 L\* of each other: the mid-tones and shadows are compressed.
- B reaches white sooner here (step 4) than on the first test (step 8): this print ran darker.
- The B photo has a round dark spot and a lifted corner. They look like tissue faults (not on
  the films).

Result: duplicates stay the default. Next: the duplicate chart films (jobs 3201/3202) contact
printed at this exposure and read into a stack curve.

## Stack curve v1 (2026-12-15)

`carbon-orange-stack-duplicates-v1.oqproc`: a first stack curve for two duplicate orange films,
built from the B wedge readings above (31 steps, medium smoothing) with `build_process_curve`,
on top of the v0 (identity) process curve. It moves the photo's tones off the white steps 0-4 and
the flat shadows past step 22. Predicted L\* at photo 0, 10 ... 100%: 22 28 37 45 52 59 66 73 79
86 87. It comes from a cockled scan of a wedge, so it is rough: the next pass reads a full chart.

Chart films through it: `openquad negative chart.tif --colour orange --process
carbon-orange-letter.oqproc --registration --stack duplicates --coats-curve
carbon-orange-stack-duplicates-v1.oqproc` (chart from `openquad target --kind chart-photo`),
5.88 x 5.66 in, new disc targets cut clear on both films, labelled "OpenQuad stack chart v1,
duplicates, orange, 2026-12-15, film k of 2". These replace the unprinted-through chart films
from jobs 3201/3202 (identity curve, old black targets). Read the contact print with
`openquad chart SCAN --process carbon-orange-stack-duplicates-v1.oqproc` to refine the curve.

- 2026-12-15 09:12: both v1 chart films printed on the ET-2900, jobs 3205 (film 1) and 3206
  (film 2), same settings as before (Letter, 300 ppi, premium glossy, high quality).
- Contact print: not made yet. Use the B/C print's exposure.
