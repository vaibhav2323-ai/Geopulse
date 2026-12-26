# Test report (version 1.1.0, 24 December 2026)

This page is about whether the system **works**. How **exact** it is stands in [PLATFORM_RESULTS](../research/PLATFORM_RESULTS.md).

## Automatic tests
| Tests | Result |
|---|---|
| Python tests of the pipeline, API, accounts, jobs, monitoring, tiles, event engine, radar tracks and evidence check (`python -m pytest`) | 204 passed, 5 skipped |
| Web app unit tests (`npm test`) | 10 passed |
| Type check, lint and build of the web app | no errors |

One test failed a single time when two test runs shared the processor. It passed in every later run, also under load, and its name was not recorded, so the cause is not known.

The skipped tests need online services or keys (Planetary Computer, Copernicus, ohsome). The automatic tests use made-up images that are marked as test data. No result in RESULTS.md comes from them.

## Tests on the running system with real satellite data
| What | Result |
|---|---|
| Images at 120 random points on land | 120 of 120 have images |
| Search and full analysis in 20 places | 19 finished; the 20th is open ocean and gives a clear message |
| Four study regions, 2018 to 2026, three detectors | all finished |
| Large area across Luxembourg, Belgium and Germany, 3,750 km², 16 tiles | 14 tiles finished, 2 too cloudy in the chosen months; the work went on after the server was restarted in the middle |
| Memory after the work of four regions | the worker gives finished image memory back; the language model server keeps no old prompts |
| Growth prediction in four regions | finished |
| Yearly land-cover comparison | finished |
| Scheduled monitoring, five areas | started by the scheduler, new images found, events updated, alerts created |
| AI explanations, answers and agent reports with the real local models | 11 explanations, 32 questions and 4 agent reports finished; see RESULTS |
| Cancelling a job | works |
| Email alert | delivered to a local test mail server; not tested with a real mail provider |
| Webhook alert | an address inside the own network is refused; not tested with a real receiver |
| Upgrade of a v0.6.0 database | copy written, events kept |
| Roles | a viewer cannot start work or see users; without sign-in nothing is readable; requests from other web sites are refused |
| Docker containers built from the final code | all five services healthy; a new area at Pune airport took under 2 minutes, Hinjawadi (Pune) finished with index, network and radar while an agent report ran beside it; AI explanation 78 seconds; agent report under 5 minutes; daily backup readable |
| All pages in Chromium, 1280 and 390 pixels wide | open without errors |

## Tests of version 1.1 on the running system
| What | Result |
|---|---|
| Assistant in the browser and in the containers: places, analyses, comparisons, predictions, monitoring, reports, follow-up questions | works; the steps shown are the tools that ran |
| Building changes in a 20 km wide area (Jammu) | first run wrongly said "none"; corrected, now 747 changes since 2020 |
| Suggestions and automatic work after a check | created from stored numbers; one kind of suggestion was false for Thane Creek and was corrected |
| Area report as web page, PDF and data | works in the browser and in the containers |
| Upgrade of a 1.0.0 database (schema 3 to 6) | by itself at the first start, events kept |
| Containers of version 1.1.0 | healthy; assistant answer in 16 seconds |
| Limit of open assistant requests for each person | the fourth open request is refused, other users go on |

## Not tested
- A public server with a real domain and certificate.
- Many real users at the same time. With 50 simulated users who never pause, one processor-bound server answered 175 requests per second without errors, the slowest 5 % after 0.5 seconds. AI answers wait in line, two at a time.
- Browsers other than Chromium.
- ARM64 servers. The image recipe supports them, but it was built and run on x86-64 only.
