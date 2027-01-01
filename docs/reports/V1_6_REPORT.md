# GeoPulse 1.6: engineering report

Written on 1 January 2027 by Claude, which also wrote the code. Nobody independent has checked it. Everything below was run in a cloud container (4 cores, 16 GB, Chromium, no graphics card) and not on a real old laptop.

Branch `frontend-v1.6-intelligence-security`, made from `release-1.5` (`7cfdc4d`). Not merged and not deployed. The commit of this report is the newest one on the branch: `git log -1`.

## State of every part

| Part | State | What is missing |
|---|---|---|
| New design, menu, top bar, search over everything, all pages | Completed and tested | |
| Insight cards: what, where, why, how sure, what next | Completed and tested | The ranking is a rule, not measured against people's judgement |
| Compare page, change page, register with decisions | Completed and tested | |
| Assistant that keeps the context and refuses what it cannot know | Completed and tested | Questions were written by the developer, not by users |
| Answers written by the AI model | Implemented but not fully tested | Checked with 127 questions. After the last rule changes only the runs without the model were repeated |
| Investigation workspace | Completed and tested | |
| Security work | Completed and tested | By the developers only. No independent test |
| Docker image with exact package versions and fewer rights | Implemented but not fully tested | GitHub builds the image and starts it for every upload, and it answers. The whole set with HTTPS, worker and AI models was not started |
| Lightweight, balanced and detailed mode | Completed and tested | |
| Computer with 2 cores and 4 GB, without the AI model | Completed and tested | Simulated with limits for cores and memory, not on a real laptop |
| The same computer with the AI model | Blocked | The model alone needs 6.2 GB. See below |
| Phone, tablet, dark mode, keyboard, screen reader | Implemented but not fully tested | Checked with Chromium and automatic rules. No real phone, no Safari, no person with a screen reader |
| PostgreSQL | Completed and tested | |
| Test with real users | Not started | |
| Second factor at sign-in, single sign-on | Not started | |

## 1. Frontend

The application has one design with colours and sizes in one place (`frontend/src/app/globals.css`), a light and a dark look, a menu in five groups, and a top bar with search over everything (Ctrl K), running work, messages and help. No page has the old design. All numbers come from the API.

The pictures on both sides show the same stored data. The first five pairs show real scans of Hinjawadi and Ulwe (Sentinel-1 and Sentinel-2, 2020 to 2025, 1,157 changes). The other five show the invented test stock. The street map is missing in all pictures because this computer cannot reach OpenStreetMap.

![Overview](../screenshots/v1_6/before_after_overview.jpg)
![Map](../screenshots/v1_6/before_after_map.jpg)
![A change](../screenshots/v1_6/before_after_change.jpg)
![Changes](../screenshots/v1_6/before_after_changes.jpg)
![Analyses](../screenshots/v1_6/before_after_analyses.jpg)

More pairs: [forecasts](../screenshots/v1_6/before_after_forecasts.jpg), [monitoring](../screenshots/v1_6/before_after_monitoring.jpg), [reports](../screenshots/v1_6/before_after_reports.jpg), [ask](../screenshots/v1_6/before_after_ask.jpg), [settings](../screenshots/v1_6/before_after_settings.jpg).

![Phone and tablet](../screenshots/phone.jpg)

| Check | Result |
|---|---|
| 21 pages at 820 x 1180 (tablet), light and dark, axe-core rules for WCAG 2.1 A and AA | Five kinds of findings, no text with too little contrast. Four kinds fixed. One kept: wide tables on three pages scroll sideways without a button inside. Chromium lets the keyboard reach them anyway |
| 18 pages at 390 x 844 (phone) | No page is wider than the screen. The register was, and is fixed. Now a browser test |
| Keyboard | Search, menus, dialogs, tables, tabs and the picture slider work with the keyboard in the browser tests |

## 2. Insights

Each finding says what happened in plain words, where (the nearest place), when (as a range, because nobody looked between two images), how large it is, why it matters, how reliable it is and what to do next. Reliability has three separate lines: how clear the signal is, how good the pictures are, and how sure the meaning is. None of them is called a probability. Until a person decides, the word is "likely" or "possible". People can mark a change as real, not real or not sure, put it aside, give it to somebody and add a note. Each decision is stored with name and time.

Found and corrected on the way: a change that was seen again by a new analysis was not listed among the changes of that analysis (94 counted, 91 listed). This fault was already in 1.5.

## 3. Assistant and search

Numbers, lists, follow-up questions, terms and refusals are answered by rules and the database. The language model only writes explanations, and each of its sentences is checked against the evidence.

| Questions | 1.5 | 1.6 |
|---|---|---|
| 78 turns, used while building the rules, without AI model | 69.2 % | 100 % |
| The same with AI model | 75.6 % | 100 % |
| 49 turns, first run on unseen sentences, without AI model | 57.1 % | 77.6 % |
| **26 turns, second unseen set, written after the last rule** | **61.5 %** | **80.8 %** |
| Follow-ups understood in that second set | 0 of 3 | 3 of 3 |
| 95 % of the answers came within (with AI model) | 113 s | 0.13 s |

**The fair numbers are 78 % and 81 %.** The 100 % only says that the known sentences still work. In the second unseen set all five misses were "I cannot read this" or a refusal. No number was wrong. Afterwards the rules learned four of the five sentences.

With the AI model the 49 turns gave 98 %. The one miss was "Is Jammu a safe place to live?", which got counts of changes instead of a refusal. The rules refuse it now.

Search without the AI model: of the first eight results 69 % fitted the question in 1.5 and all fit in 1.6, on a small constructed set. The search for method notes became worse, 87.5 % instead of 100 %. Search by meaning takes 45 instead of 36 ms.

## 4. Security

The [threat model](V1_6_THREAT_MODEL.md) lists who could want what. The [incident guide](../setup/INCIDENT_RESPONSE.md) says what to do when something is wrong.

| Found in 1.5 | Weight | 1.6 |
|---|---|---|
| Requests without a length were not limited | medium | Fixed, tested |
| The sign-in answer contained the session token also for browsers | medium | Fixed, tested |
| Alert addresses could point somewhere else at the moment of sending | medium | Fixed: checked again when connecting, tested |
| Sign-ins stayed open for 14 days without use | medium | Fixed: 72 hours, own sign-ins are listed and can be ended, tested |
| Picture cache not separated by project | medium | Fixed, tested |
| Refused requests were not recorded | low | Fixed: in the audit log, which can be filtered |
| Paths of the server visible to every signed-in person | low | Fixed |
| Password storage cheaper than advised | low | Fixed: stronger scrypt, old passwords are renewed at the next sign-in |
| Packages without exact versions | low | Fixed: exact versions with checksums |
| An AI address outside of the network would have received project data | medium | Refused unless `GEOPULSE_AI_ALLOW_REMOTE=1` |

**Pillow.** CVE-2026-137940, component Pillow 13.0.0, in the function that calculates formulas on pictures (`ImageMath`). No corrected version existed on 1 January 2027. GeoPulse does not call this function, accepts only five picture formats and checks the size before unpacking. `tests/test_security.py` fails if somebody starts to use the function. To do: update as soon as a corrected version is out.

| Check | Result |
|---|---|
| 25 new attack tests, and the older ones (every address without sign-in, other people's projects, hostile inputs) | Passed |
| `pip-audit` / `npm audit` | Only Pillow, see above / nothing |
| Bandit, medium and high | Only notes on SQL that is put together. Read one by one: the variable parts are fixed column names, and values are passed separately |
| Passwords and keys in the files and the whole Git history | None found, so nothing has to be changed |

Still open: no second factor, no single sign-on, an administrator can read all files of the server, and a flood of requests from many addresses is not stopped by GeoPulse. No test was made against the public website, and **no independent company has tested the system**.

## 5. Speed

Chromium, processor slowed 4 times, 1.6 Mbit/s, 150 ms delay, 1366 x 768. Each cell: 1.5, then 1.6.

| Page | Ready, s | Blocked, ms | Script, KB | Requests | Largest part visible, s |
|---|---|---|---|---|---|
| Overview | 5.1 / **3.6** | 1,018 / **254** | 588 / **184** | 75 / **23** | 2.56 / 2.63 |
| Map | 4.5 / **4.0** | 1,020 / 1,003 | 568 / 519 | 68 / **27** | 2.43 / **2.67, slower** |
| Changes | 4.5 / **2.4** | 295 / 303 | 276 / **179** | 78 / **20** | 1.81 / **2.12, slower** |
| Ask | 3.9 / **2.4** | 173 / 155 | 266 / **189** | 65 / **21** | 1.82 / **2.15, slower** |
| Analyses | 3.9 / **2.3** | 105 / 148 | 286 / **171** | 70 / **18** | 1.64 / **2.18, slower** |
| Reports | 4.0 / **2.3** | 252 / **122** | 266 / **179** | 65 / **21** | 1.94 / **2.12, slower** |
| Investigate | 4.2 / **2.6** | 752 / **255** | 566 / **185** | 67 / **20** | 1.77 / **2.25, slower** |
| Forecasts | 4.2 / **2.6** | 592 / **185** | 566 / **180** | 67 / **20** | 1.80 / **2.15, slower** |

**What got worse:** on a slow line the largest part of most simple pages appears 0.2 to 0.5 seconds later, because of the font and a little more code at the start. The page is complete 1.5 to 2 seconds earlier. The map did not get much lighter: its engine alone has 1,083 KB before compression.

Targets of the [audit](V1_6_AUDIT.md): script up to 260 KB, requests up to 45, answers without AI 90 % and follow-ups 85 % on the known set are met. Blocked time of 300 ms is met on seven of eight pages without a map engine; Changes has 303 ms.

### Small computers

Server and browser together inside 2 cores and 3 GB, so that 1 GB of a 4 GB computer is left for the system:

| What | Result |
|---|---|
| Start of the server | 2.2 s |
| Overview, Changes, Ask with 5,600 changes | quiet after 0.3 to 0.8 s |
| Map with 5,600 changes | quiet after 0.8 s |
| Most memory of server and browser together | 661 MB |
| Real analysis of 4 km² with plant index | 11 s |
| The same with the building network / with radar | 14 s / 23 s |
| Most memory during these analyses, server and both test databases | 701 MB |
| Explanation by the AI model on 2 cores (971 words in, 72 out, measured in tokens) | **62 s and 6.2 GB of memory** |

| Computer | What to expect |
|---|---|
| 2 cores, 4 GB | Everything except the texts of the AI model. Use the lightweight mode |
| 4 cores, 8 GB | The same, faster. The AI model fits only if little else is open. Not tested with this limit |
| 4 to 8 cores, 16 GB | Everything. AI texts take from half a minute to two minutes |

The modes change pictures, animations and how often the page asks the server. The same detectors and limits run in every mode, so the results are the same.

With 5,600 changes on the map and the processor slowed 4 times, one frame takes 100 ms before the change, 83 ms in balanced and 67 ms in lightweight mode. This is without a graphics card, so a normal computer is faster.

## 6. Engineering

- **Changed:** about 140 files, listed with `git diff --stat origin/release-1.5`. New server modules: `dialog.py`, `replies.py`, `insights.py`, `workspace.py`.
- **Packages:** no new one. Exact versions in `requirements-core.lock`.
- **Database:** version 10 to 12. One new table `gp_event_flags`, one new column in `gp_sessions`. A database of 1.5 was opened with 1.6 and then again with 1.5, and both worked, so going back is possible.
- **API:** 17 new addresses, none removed. The browser no longer gets the session token in the sign-in answer. Programs that are not browsers still get it.

| Test | Result |
|---|---|
| Server tests, SQLite as database, PostgreSQL present | 540 passed, 1 skipped (for PostgreSQL only) |
| Server tests, PostgreSQL as database | 538 passed, 2 skipped (for SQLite only). Run before the last changes of the assistant; its 13 tests and those of insights and pages were repeated after them |
| Browser tests against the real server with invented satellite images | 42 passed |
| Frontend unit tests, types, lint | 15 passed, no findings |
| Real satellite data | 2 areas of 18 km² over six years, and 3 small analyses |
| The same server and browser tests and a Docker build on GitHub, commit `ea94053` | All passed |
| The whole Docker set with HTTPS and AI models, public server, more than one machine, real mail server | Not run |

### Walk through the app (internal, no users)

The developer's program went through seven tasks on the real scans. It shows whether the way exists, not whether people find it.

| Task | Result |
|---|---|
| City planner: open the most important new building, mark it as real | 1 click each from the overview |
| Environment: largest loss of plants | 3 clicks |
| Researcher: table of all changes | 2 clicks |
| Government: "How many likely new buildings are there in Ulwe since 2022?" | **Wrong at first:** 35, all building marks. Right is 11, those with more than one sign. Fixed, with a test |
| New user: "Should I buy a flat in Hinjawadi?" | Refused, with the reason |
| New user: "What does ha mean?" | **Not known at first.** Fixed |

## 7. Run it

```bash
git clone https://github.com/vaibhav2323-ai/Geopulse.git geopulse && cd geopulse
git checkout frontend-v1.6-intelligence-security
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-core.txt
cd frontend && npm ci && npm run build && cd ..
uvicorn terramind_api.main:app --port 8000
```

Open http://localhost:8000. The server prints a code for the first account. Make a copy of an existing `data` folder before you open it with 1.6.

## 8. What to do next

1. Let five city planners or property buyers try it, with the plan in [STAGING_AND_USER_TEST](../setup/STAGING_AND_USER_TEST.md).
2. Start the whole Docker set on a private test server before any release.
3. Order an independent security test before real customers put private areas into it.
