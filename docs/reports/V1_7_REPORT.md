# GeoPulse 1.7: report on the new interface

2 January 2027, branch `frontend-v1.7-command-centre`. The state before is in [V1_7_AUDIT.md](V1_7_AUDIT.md).

## State of each part

| Part | State |
|---|---|
| Overview, Map, page of a change | Completed and tested |
| Changes, Compare, Analyses, Forecasts, Monitoring, Ask, Investigate, Reports, Projects, Administration, Account, Settings, System health, Help, advanced tools | Completed and tested. They got the new type, spacing, colours, menu and table styles and single corrections. Their structure is that of 1.6 |
| Written explanations by the AI model | Unchanged, but not tested: no language model runs on the test machine |
| Dates of the Esri high-resolution pictures | Partially implemented. The security rule of the server blocks the Esri address that gives the day. The interface then shows the day of publication and says so. One line in `terramind_api/web.py` (`MAP_HOSTS`) would solve it; it waits for approval because it is not a change of the interface |
| Street map as a background | Not fully tested: the test machine cannot reach OpenStreetMap |

## What changed

- **Type:** nine sizes from 11 to 27 pixels, 15 for running text, one to three pixels more from a width of 1800. Typeface Instrument Sans.
- **Colour:** slate neutral, one blue accent, yellow only for what is selected. Each kind of change has a colour and a shape.
- **Menu:** 240 pixels wide, groups, icons; 68 pixels when closed. All entries fit at 1366 x 768, also for administrators.
- **Overview:** grouped figures, filters, map beside a sortable review table, the selected change below, research insights.
- **Map:** docked layers with counts and legend, distance and area tools, timeline, status bar.
- **Change:** three columns with pictures, measures and meaning. Measured, model, interpretation, other explanations, check by a person and next steps are separate.

## Faults found and corrected

- After a sign-in the sign-in form could appear again until the page was loaded anew, because the browser used an answer from before the sign-in. The code that causes it came with 1.6.
- A part of a large scan showed a red error with "Try again". It now says that it stores changes only, and links to the map.

## Not touched

Server code, API addresses, requests and answers, database (version 12), sign-in, rights, results and outlines. Outside the interface only the version number, the image name in `docker-compose.yml` (so that the way back finds the old image) and documents changed. Nothing was deployed or merged.

## Packages

Added: `@radix-ui/react-popover`, `lucide-react`. The font file is delivered with the app.

## Tests

- 42 of 42 browser tests, 16 unit tests, type check, lint and build on this machine.
- GitHub: server tests with SQLite and PostgreSQL, browser tests, and the Docker image, all passed.
- Buttons that change no data were pressed on 20 pages with two real areas. No script error. The only refused request was the written explanation, which needs the language model.
- Sign-in, sign-out and all four tabs of Administration in a browser with sign-in switched on.
- Update from 1.4 and from 1.6 and the way back, with real containers and without the AI models.

## Speed

Same measurement as in the audit: 5,600 invented changes, processor slowed 4 times, 1.6 Mbit/s, 150 ms delay, 1366 x 768. One run each, so differences under about 100 ms mean nothing. 1.6 → 1.7.

| Page | Largest part visible, ms | Ready, ms | Blocked, ms | Script, KB |
|---|---|---|---|---|
| `/overview/` | 2204 → 3128 | 3210 → 3624 | 95 → 105 | 184 → 199 |
| `/` | 2300 → 2396 | 3729 → 3813 | 361 → 348 | 520 → 531 |
| `/events/` | 1860 → 1892 | 2156 → 2244 | 72 → 69 | 179 → 187 |
| `/ask/` | 1904 → 1964 | 2058 → 2139 | 42 → 39 | 189 → 199 |
| `/investigations/` | 1964 → 2028 | 2042 → 2042 | 48 → 44 | 171 → 174 |
| `/monitoring/` | 1816 → 1852 | 2041 → 2048 | 45 → 41 | 180 → 184 |
| `/reports/` | 1804 → 1852 | 2047 → 2062 | 46 → 41 | 179 → 183 |
| `/agent/` | 1880 → 1928 | 2197 → 2133 | 44 → 41 | 185 → 195 |
| `/predictions/` | 1848 → 1872 | 2248 → 2281 | 50 → 49 | 180 → 184 |

The Overview now shows a satellite picture, which 1.6 did not. It is the largest part and arrives last; the text and figures are there at about 2.1 seconds, as before.

## Limits

- No real old laptop and no real phone was used.
- Three wishes need new answers from the server and are listed in the audit: days with images in the timeline, checked changes looking different on the whole map, kinds per area in one answer. The review table sorts the rows that are loaded.
