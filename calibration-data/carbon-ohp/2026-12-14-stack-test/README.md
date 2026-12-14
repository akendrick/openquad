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
