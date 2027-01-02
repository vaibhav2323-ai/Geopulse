# GeoPulse 1.7: frontend audit before the redesign

Written on 2 January 2027 by reading version 1.6 (commit `48e9189`) and running it. Nothing was changed for this. It is the list against which the redesign is checked.

## Pages and what each one does

| Page | Address | File | What a person can do | API addresses it calls itself |
|---|---|---|---|---|
| Overview | `/overview/` | `views/Overview.tsx` | Area, kind and year filters, 8 figures that open the filtered register, Look here first, small map, years, kinds, work in the project | `/api/activity`, `/api/overview` |
| Map | `/, /?event=ID` | `views/Explore.tsx` | Place search, draw rectangle or shape, full screen, Top 10 or all changes, hide possible, 4 kinds, filters, compare dates, layers, predictions, years as range, area panel with scan, event panel, assistant, pictures on the map with divider | `/api/events/find`, `/api/events/sites`, `/api/events/{}/image`, `/api/geometry/validate`, `/api/map/picture`, `/api/map/picture.jpg`, `/api/places/reverse`, `/api/predictions`, `/api/predictions/{}` |
| Changes | `/events/` | `views/Events.tsx` | Search, filters, sorting, pages, decisions, CSV, GeoJSON and JSON | `/api/areas`, `/api/events`, `/api/events/export/{}`, `/api/events/{}`, `/api/meta` |
| A change | `/event/?id=` | `views/EventDetail.tsx` | Decisions, notes, pictures, evidence, explanation, forecast, merge, split, state, history | `/api/events`, `/api/events/{}`, `/api/events/{}/evidence/landcover`, `/api/events/{}/explain`, `/api/events/{}/forecast`, `/api/events/{}/images`, `/api/events/{}/insight`, `/api/events/{}/merge`, `/api/events/{}/profile`, `/api/events/{}/split`, `/api/meta` |
| Compare | `/compare/` | `views/Compare.tsx` | Place or change, two dates, slider, side by side, fade, single picture, outlines | `/api/areas`, `/api/events/{}`, `/api/map/outlines`, `/api/map/picture`, `/api/map/picture.jpg` |
| Analyses | `/investigations/` | `views/Investigations.tsx` | Filter, progress, cancel, open result | `/api/analyses`, `/api/jobs/{}/cancel` |
| An analysis | `/investigation/?id=` | `views/Investigation.tsx` | Results, layers, pixel values, exports, report | `/api/events`, `/api/investigations/{}`, `/api/investigations/{}/inspect`, `/api/investigations/{}/results`, `/api/reports/{}` |
| New analysis | `/new/` | `views/NewInvestigation.tsx` | Five steps, image search, checks | `/api/investigations`, `/api/meta`, `/api/observations/search` |
| Large areas | `/large-areas/` | `views/LargeAreas.tsx` | Plan, start, progress of parts, cancel | `/api/jobs/{}/cancel`, `/api/large-areas`, `/api/large-areas/plan`, `/api/large-areas/{}` |
| Compare regions | `/regions/` | `views/Regions.tsx` | Two or more areas side by side | `/api/regions/summary` |
| Forecasts | `/predictions/` | `views/Predictions.tsx` | Start, list, chart with range, map | `/api/predictions`, `/api/predictions/{}` |
| Monitoring | `/monitoring/` | `views/Monitoring.tsx` | Areas, schedule, pause, run now, runs, alerts, suggestions | `/api/monitors`, `/api/monitors/runs`, `/api/monitors/{}`, `/api/notifications`, `/api/notifications/read` |
| Ask | `/ask/` | `views/Ask.tsx` | Threads, sources, documents, delete | `/api/ask/history`, `/api/ask/{}`, `/api/assistant/threads`, `/api/assistant/threads/{}`, `/api/documents`, `/api/documents/{}` |
| Investigate | `/agent/` | `views/Agent.tsx` | Start, steps, findings, evidence, again | `/api/agent/investigations`, `/api/agent/investigations/{}`, `/api/agent/investigations/{}/again` |
| Reports | `/reports/` | `views/Reports.tsx` | Make, open, print, download | `/api/actions/report`, `/api/agent/investigations`, `/api/area-reports`, `/api/area-reports/{}/{}`, `/api/events/export/csv`, `/api/events/export/geojson`, `/api/events/export/json`, `/api/investigations`, `/api/investigations/{}/exports/{}`, `/api/reports/{}` |
| Projects | `/projects/` | `views/Projects.tsx` | Create, members, copy areas, export, archive, restore, remove | `/api/projects`, `/api/projects-closed`, `/api/projects/{}`, `/api/projects/{}/archive`, `/api/projects/{}/areas`, `/api/projects/{}/areas/{}/transfer`, `/api/projects/{}/export`, `/api/projects/{}/members`, `/api/projects/{}/members/{}`, `/api/projects/{}/remove`, `/api/projects/{}/restore`, `/api/projects/{}/usage` |
| Administration | `/admin/` | `views/Admin.tsx` | People, invitations, projects, security log, errors | `/api/admin/audit`, `/api/admin/errors`, `/api/admin/health`, `/api/admin/invites`, `/api/admin/invites/{}`, `/api/admin/projects`, `/api/admin/projects/{}/restore`, `/api/admin/users`, `/api/admin/users/{}`, `/api/admin/users/{}/sign-out` |
| System health | `/system/` | `views/SystemHealth.tsx` | Services, queue, storage | `/api/admin/health`, `/api/admin/index`, `/api/admin/services`, `/api/admin/storage`, `/api/admin/storage/clean`, `/api/jobs`, `/api/jobs/{}/cancel`, `/api/system/status` |
| Account | `/account/` | `views/Account.tsx` | Password, signed-in devices | `/api/auth/password`, `/api/auth/sessions`, `/api/auth/sessions/{}`, `/api/auth/sign-out-elsewhere` |
| Settings | `/settings/` | `views/Settings.tsx` | Appearance, speed mode, server address | `/api/health` |
| Help, All tools, Sign in | `/help/, /more/` | `views/Help.tsx` | Terms, page list, sign-in, set-up, invitation | none |
| Advanced tools | `/advanced/* (16 pages)` | `views/AdvancedTools.tsx` | Pixel inspector, history, sectors, pairs, context, Copernicus, saved areas, exports, diagnostics | `/api/context/landcover`, `/api/context/osm-roads`, `/api/copernicus/sentinel1/search`, `/api/copernicus/status`, `/api/docs`, `/api/events/export/geojson`, `/api/events/export/json`, `/api/events/legacy`, `/api/health`, `/api/investigations`, `/api/meta`, `/api/observations/search`, `/api/providers/status`, `/api/rois`, `/api/rois/{}`, `/api/rois/{}/check`, `/api/runs`, `/api/tools/compare-images` |

Shared parts with their own calls: `AreaChooser.tsx` (`/api/areas`, `/api/geometry/validate`); `DetectorChoice.tsx` (`/api/system/status`); `Insight.tsx` (`/api/events/{}`, `/api/events/{}/decision`, `/api/events/{}/insight`, `/api/insights`, `/api/people`); `InvestigationPicker.tsx` (`/api/investigations`, `/api/investigations/{}/results`); `JobProgress.tsx` (`/api/jobs/{}`, `/api/jobs/{}/cancel`); `PlaceSearch.tsx` (`/api/places/search`, `/api/places/{}`); `RoiPicker.tsx` (`/api/geometry/validate`, `/api/rois`); `Search.tsx` (`/api/search`); `Shell.tsx` (`/api/projects`); `Suggestions.tsx` (`/api/suggestions`, `/api/suggestions/{}/dismiss`); `Topbar.tsx` (`/api/activity`, `/api/notifications/read`); `AreaPanel.tsx` (`/api/actions/changes`, `/api/actions/report`, `/api/area-reports/{}/report.html`, `/api/area-reports/{}/report.pdf`, `/api/events/overview`, `/api/scan/status`); `Assistant.tsx` (`/api/assistant/messages`, `/api/assistant/threads`, `/api/assistant/threads/{}`, `/api/assistant/threads/{}/confirm`, `/api/assistant/threads/{}/stop`); `EventPanel.tsx` (`/api/events/{}`, `/api/events/{}/insight`, `/api/events/{}/profile`); `EventPictures.tsx` (`/api/events/{}/image`, `/api/events/{}/images`); `ExploreMap.tsx` (`/api/map/events/{z}/{x}/{y}`); `Sites.tsx` (`/api/events/{}/image`, `/api/events/{}/images`).

## State that must survive

| What | Where it is kept |
|---|---|
| Open project | server, chosen with `/api/projects/{id}/select` |
| Position of the map | `localStorage`, `geopulse.view` |
| Open change | address, `?event=` |
| Area handed from page to page | `sessionStorage`, `geopulse.area`, used once |
| Filters of the register | address |
| Appearance, speed mode, menu width | `localStorage` |
| Rights | `useCanEdit()` and the role; the server checks again |

## Packages

Next.js 16.5, React 19.3, TypeScript, Tailwind CSS 4.3, MapLibre GL 6.21. No component library and no icon library: both are hand-made today. The app is a static export that the Python server delivers, so nothing may need a Next.js server.

## Browser tests before the redesign

All 42 pass on this machine in 1.5 minutes, against the real server with invented images.

## Speed of 1.6 on this machine

5,600 invented changes, Chromium, processor slowed 4 times, 1.6 Mbit/s, 150 ms delay, 1366 x 768, one run. `node tests/perf/measure.mjs`. Compare only with numbers from the same machine.

| Page | Largest part visible, ms | Ready, ms | Blocked, ms | Script, KB | Requests | of these API | Memory, MB |
|---|---|---|---|---|---|---|---|
| `/overview/` | 2204 | 3210 | 95 | 184 | 23 | 8 | 5.9 |
| `/` | 2300 | 3729 | 361 | 520 | 27 | 6 | 9.5 |
| `/events/` | 1860 | 2156 | 72 | 179 | 20 | 6 | 6.3 |
| `/ask/` | 1904 | 2058 | 42 | 189 | 21 | 6 | 5.1 |
| `/investigations/` | 1964 | 2042 | 48 | 171 | 18 | 4 | 4.7 |
| `/monitoring/` | 1816 | 2041 | 45 | 180 | 19 | 4 | 4.7 |
| `/reports/` | 1804 | 2047 | 46 | 179 | 21 | 6 | 4.9 |
| `/agent/` | 1880 | 2197 | 44 | 185 | 20 | 5 | 4.9 |
| `/predictions/` | 1848 | 2248 | 50 | 180 | 20 | 5 | 4.9 |

## Needs that the API does not meet today

These are written down instead of being imitated in the interface.

| Wish of the brief | What is missing |
|---|---|
| Days with images in the timeline of the map | No address lists them for a map view |
| Verified changes look different among all changes on the map | The map tiles do not carry the review state. The numbered places do |
| Kinds per area on the overview | Not in one answer. `/api/overview?region=` gives it for one area at a time |
