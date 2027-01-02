# Report on version 1.8.0

Everything here was measured or tested on 2 January 2027 on a computer with 4 processor cores, 16 GB memory and no graphics card, with the real archive of Sentinel-1 and Sentinel-2. Not on the live server.

## Scanning: where the time went in 1.7

Scan of 154 km² at Hinjawadi, Pune, in 4 parts, images from 2022 to 2026. Seconds of wall clock in which a stage was active; stages overlap.

| Stage | 1.7 |
|---|---|
| Looking for radar scenes | 51.7 |
| Reading radar images | 43.0 |
| Reading optical images | 23.2 |
| Building network | 14.8 |
| Saving changes | 11.4 |
| Search index | 7.0 |
| River bed check | 6.5 |
| Linking changes | 5.9 |
| Index detection | 5.4 |

The processor was busy for 26 % of the time. The cause was waiting: parts of 7 km downloaded the same 10 km pieces of an image, and the same lists of scenes, again and again.

Changes: each piece of an image is read once and kept (at most 4 GB), lists are shared by all parts, writes are joined, and the number of things done at the same time follows the computer. The detection methods and their limits were not touched.

## Scanning: before and after

| | Time | Downloaded | Processor time | Most memory |
|---|---|---|---|---|
| **154 km², 4 parts** | | | | |
| 1.7 | 145.4 s | 1,550 MB | 153 s | 1,822 MB |
| 1.8, one part at a time | 89.7 s | 638 MB | 137 s | 2,251 MB |
| 1.8, two at a time | 82.9 s | 648 MB | 145 s | 2,639 MB |
| 1.8, three at a time | 92.2 s | 659 MB | 150 s | 2,539 MB |
| 1.8, everything stored by an earlier scan | 60.8 s | 12 MB | 129 s | 1,977 MB |
| 1.8, profile `low`, everything stored | 72.7 s | 12 MB | 120 s | 1,645 MB |
| **357 km², 9 parts** | | | | |
| 1.7 | 332.3 s | 3,611 MB | 381 s | 2,213 MB |
| 1.8, two at a time | 180.0 s | 1,063 MB | 356 s | 2,745 MB |

- No part failed. **All 2,512 and all 5,405 detections are identical** with those of 1.7, and so are the 2,140 and 4,602 changes made from them.
- Per part of the larger scan: about 37 s before, 20 s after.
- The new version needs more memory at its peak, except in the profile `low`. Three parts at a time were not faster than two on this computer.
- Each setup was measured once. Times depend on the archive and the line.
- Hard stop after 2 of 4 parts: the rest took 32.4 s and 127 MB, and finished parts were not computed again. The 2,512 detections are the same, but they were joined into 2,141 instead of 2,140 changes, because the order of linking was different.

## Blurry pictures

The files were smaller than the source: a place of 1.2 km became a file of 240 pixels, which the browser and the report then enlarged a second time, after strong compression with reduced colour. Now a picture has every pixel that the satellite took, is enlarged once by a whole number with a good filter, and is compressed lightly. Edges are clearer, as the pictures show. No detail was added. **One Sentinel-2 pixel is 10 m wide, so single houses and cars cannot be seen**, at any zoom. Sharper pictures from Esri are offered beside them, with their own date where Esri gives one.

## Reports

Five kinds, as a web page, PDF and data file, made and looked at page by page with the real scan above: study area, one change, changes over time, environment and urban development, between 12 and 20 pages. Numbers come from stored records only. Interpretations stand in marked boxes. The order of places follows a published rule with its factors shown. With an AI model a discussion can be added; it is marked, and each sentence is checked against the results.

## Tests

| | Result |
|---|---|
| Server tests | 574 passed, 5 skipped (they need the live archive or PostgreSQL) |
| Tests in the browser | 40 passed. Three of them failed in the first full run: two looked for texts that were changed, and one found the menu 4 pixels too tall in a very low window, which was fixed. Only those three were run again |
| Small tests of the pages | 15 passed |
| Type check, code check, build | no errors |
| 21 pages at 1366 × 768 | nothing wider than the window, no page error |

## Known limitations

- **The hosted AI was not called with a real key.** Limits, errors, retries and the way back to the AI on the server are tested with a copy of the service.
- Not tried on the live server, and not under many users at the same time.
- No ground truth was collected for Hinjawadi, so there is no accuracy figure for it. In an earlier test about 6 of 10 building marks with such a score were on a new building, and most buildings under 150 m² were missed.
- Few images per year: most changes cannot yet be called lasting or temporary, and the reports say so.
- Large fields can look like construction. They are marked as weak evidence and no longer stand first.
- The detailed answers of the AI on the server still take up to a minute on a processor.

## Going back

Nothing in the database changed shape. `deploy/update.sh --back` brings back the version before, and the branch of 1.7 is untouched.
