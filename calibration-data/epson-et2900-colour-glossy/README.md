# Epson ET-2900, Letter glossy photo paper: colour calibration (phase 6)

Printer queue `EPSON_ET_2900_Series` (AirPrint), straight to the printer (`lp`), options
`MediaType=photographic-high-gloss`, `cupsPrintQuality=High`, `PageSize=Letter`, sent as sRGB.
The fine target (`--fine`: 768 patches, two pages). Scanned on the Epson's own flatbed over
eSCL (https), Photo intent (Document intent clips; see the log).

**No scanner model yet** (no IT8.7/2 target): scans are read as sRGB, adapted to D50. ΔE figures
here measure consistency between what the model predicts and what the same scanner sees, not
absolute colour accuracy.

Plain paper was tried first (`../epson-et2900-colour-plain/`) and set aside for glossy: its
cyan and greens printed weak, with a clean nozzle check.

## Log

- 2026-11-25 09:51: fine target printed, page 1 job 3180, page 2 job 3181, after the Epson's
  own calibration program. Drying before scanning: 1 hour minimum, longer is better on glossy.
- 2026-11-25 10:49–10:52: Document-intent scans (`target-1of2-scan-1.jpg`,
  `target-2of2-scan-1.jpg`); page 1 again placed against the glass's guide edge
  (`target-1of2-scan-2.jpg`). All three read 0.8° tilted: the scanner's guide edge is out
  by that much. OpenQuad now straightens scans tilted up to 3°. Rescan repeatability on
  page 1: 0.18 ΔE00 mean, 1.04 worst.
- Document intent clips on this scanner: 24 patches read L\* 0 (sRGB values up to about 95
  in one channel) and the paper reads pure white. Photo intent (`target-1of2-scan-photo.jpg`)
  keeps the shadows apart (darkest patches 19–57 of 255) and the paper below white, and
  scans the whole page (the Canon's Photo intent cropped). **The Epson is scanned with
  Photo intent from here on.**
- 2026-11-25: Photo-intent scans of both pages (`target-*-scan-photo.jpg`) measured into
  `measured-photo-1.json`: darkest patch L\* 6.7, paper white L\* 98.7, nothing clipped.
  Profile v0 built (`run/`): fit 0.47 ΔE00 mean, held-out patches 1.04 mean (95% 2.23,
  worst 6.57); black L\* 6.6; greys neutral through the profile.
- 2026-11-25 17:46: v0 verification page (job 3182) and the driver comparison (job 3183, the
  same 144 colours sent as plain sRGB) printed on high-gloss, High quality.
- 2026-11-25 17:48: jobs 3182–3183 came out wrong (a print error); both sent again with the same settings, jobs 3184 (verification) and 3185 (driver).
- **Corrected 2026-12-02:** the two unlabelled 144-patch sheets (v0 and driver) were swapped
  when they were first scanned, so their scans, scores and the conclusions drawn from them were
  recorded the wrong way round. Nothing was reprinted: each scan was told apart by which
  sheet's layout the profile's model predicts (about 1 ΔE00 as the right sheet, about 6 as the
  other). The scans are renamed, both reports rebuilt from the right scans, and the entries
  below are as corrected. Commit 82ca082's message still carries the wrong conclusion.
- 2026-11-25 19:17: the first scan of the sheet on the glass timed out mid-download and the
  printer's `.local` name stopped resolving; the stuck scan job was closed and the page scanned
  by IP (`https://192.168.2.236`), Photo intent. Taken for the v0 sheet; it was the driver sheet
  (`driver-scan.jpg`).
- 2026-11-25 19:25: the other sheet, the v0 verification (`v0-verify-scan.jpg`).
- v0 verification: 73 of 144 colours printable; **ΔE00 mean 1.19** (95% 2.47); colour checker
  1.29, skin 1.03, photo colours 1.09. Greys: worst cast 2.1 (goal under 3), **worst tone
  3.0 L\*, the only goal not met** (under 2).
- Driver comparison, the same colours sent as plain sRGB: mean 5.11 ΔE00 (95% 8.56); greys
  worst cast 4.4, worst tone 3.0 L\*. Read through a scanner taken as sRGB, so both are the
  print-and-scan loop agreeing with itself, not absolute measures.
- The scanner isn't adapting to content: the v0 sheet scanned full-page and cropped to its
  patches (`v0-verify-scan-cropped.jpg`) differs by 0.4 of 255 on average.
- 2026-11-25 evening: the driver sheet scanned again (`driver-scan-2.jpg`), within 0.4 of 255 of
  its first scan; the v0 sheet scanned again (`v0-verify-scan-2.jpg`), within 0.8 of 255. The
  repeats score 5.15 (driver) and 0.99 (v0; 95% 1.94, cast 1.6, tone 3.2 L\*).
- 2026-11-25 evening: target page 1 scanned again in Photo intent
  (`target-1of2-scan-photo-evening.jpg`): within **0.59 ΔE00** mean (95% 1.46) of its
  morning scan, so neither the target nor the scanner has moved.
- 2026-12-02: the labelled target reprinted from Preview (job 3193: high gloss, High, Letter,
  application colour matching). Page 1 scanned in Photo intent
  (`reprint/target-1of2-scan-photo.jpg`): mean **0.51 ΔE00** (95% 1.06, worst 2.31) from the
  first print's morning scan, 0.82 from its evening scan. The printer is steady and the Preview
  route prints the same as `lp`. Page 2 of the reprint is not scanned.
- 2026-12-02: v1 refined from the corrected v0 measurement (`run/glossy-v1.*`, default damping
  0.5); no page made or printed. Estimated from v0's measured greys (not measured on v1):
  worst tone about 2.1 L\* (goal 2; L\* 15 is the dark end, 95 the light), worst cast about 1.8.
  Full damping would come to about 1.3 and 2.2.
- 2026-12-05 13:32: photo test of v1 (as built, damping 0.5) against the driver. Andrew Rodney's
  2014 printer test file (digitaldog.net; 16-bit Adobe RGB, 2000x2500 at 250 ppi; not kept here:
  it isn't ours to redistribute), printed twice at 8x10 in, same settings as the target: job
  3196 converted through `run/glossy-v1.icc` (what `print --colour-profile` does), job 3197
  converted from Adobe RGB to sRGB with no OpenQuad profile (the driver's own colour management).
  Each carries a printed label saying which it is. Judged side by side by eye:
  v1 has a mild yellow cast; the driver a very slight magenta cast; the driver blends the
  mid-tone colours much more smoothly.
  - Why yellow: with no scanner model, the scanner read v0's greys as slightly blue (b\* -0.5
    to -2), so v1 added yellow (in the highlights it sends b\* +0.6 to +0.9 more than v0).
    The eye disagrees with the scanner, so the scanner's own bias is the likely cause.
  - Banding: v1's colour transitions are too abrupt, with obvious banding. v1's tables
    turn back on themselves in places (7 direction flips along a grey to cyan ramp, 6 to
    blue; the driver is a smooth matrix with none).
- Banding fixed in the profile builder (inverse tables smoothed, held more loosely past the
  gamut's edge). `run/glossy-v1-smoothed.icc` is v1's model rebuilt with the new tables: 12
  turns along the 18 test gradients instead of 129, the sharpest bend 1.7 levels instead of 5.6.
  `glossy-v1.icc` stays as printed. Dog page made through it (`dog-v1-smoothed.tif`, outside the
  repo).
- 2026-12-07 18:34: that dog page printed through `run/glossy-v1-smoothed.icc`, same settings
  as the target and the earlier photo tests: job 3198, labelled "through profile glossy-v1,
  smoothed tables". To be judged against jobs 3196 and 3197 for banding.
- From here every sheet carries a printed label saying what it is (kind, run, version,
  page, file, date).
