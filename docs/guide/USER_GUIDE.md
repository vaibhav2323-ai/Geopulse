# User guide (version 1.8.0)

**Overview** says what changed and what to look at first. The **Map** is the place to work: everything a new user needs can be done from there. **Changes** is the same data as a list that can be searched and downloaded. **All tools** lists every page. The search at the top (Ctrl K) finds changes, areas, places and pages.

## Look here first

The overview lists the places that stand out. Each card says what happened, where, when, why it matters, how reliable it is and what to do next.

| Button | Effect |
|---|---|
| It is real, Not real | Stores your decision with your name. Until then a change is only likely or possible |
| Put aside | Takes it from the list without deciding |
| Ask somebody | Gives it to another person, who sees it under **Given to me** |
| Evidence and reasons | Opens the page of the change |

Reliability has three lines: how clear the signal is, how good the pictures are, and how sure the meaning is. None of them is a probability.

The name above the menu is the open project. Click it to switch, or to create a private project that only its members can see.

## Ten things to do

| You want to | Do this |
|---|---|
| 1. Find any place | Type a city, village, country or coordinates in the box above the map. |
| 2. Choose an area | Pick a search result, or draw a rectangle or a shape with the two buttons on the left. |
| 3. See what changed | Press **Scan the whole area** in the panel. The bar shows which part is done, and changes appear as soon as their part is ready. A city like Jammu takes about ten minutes. You can close the page. If a part was scanned before, **Scan the rest** reads only what is missing. |
| 4. Go through the years | Click a year in the bar under the map. Coloured dots are changes: orange buildings, green plants, blue water, purple radar. |
| 5. Look at one change | Click it. The panel shows real satellite pictures from before and after, how it went on, why it is ranked where it is, and changes near it. Radar pictures also work under clouds. |
| 6. Get an explanation | The **Short answer** in the panel says at once what changed, why it matters, how sure it is and what to do next. **Investigate** adds the explanation of the AI. |
| 7. Compare two dates | **Compare dates** above the map shows the clearest images near any two dates with a divider to move. |
| 8. See predictions | **Layers** shows a finished prediction on the map. Make a new one with **Predict growth**. |
| 9. Watch an area | **Check it regularly**, then choose how often. |
| 10. Make a report | **Make a report**. It has a web page, a PDF and a data file, all listed under **Reports**. |

## Every change, or the numbered places

After you choose an area, the map shows **every change** in it. Full dots have more than one sign. Rings are possible changes with weak evidence; **Hide possible ones** takes them away. **Top 10** shows the ten most important places in view, numbered on the map and in the list. Changes that lie close together count as one place. **Show 10 more** goes on to 50, and **All changes** shows every detection as before.

Each place says what changed, where, how large it is, when it began, and how strong the evidence is:

| Evidence | Meaning |
|---|---|
| Strong | Radar and optical satellites show it on the same ground, and it was seen in at least two separate periods, or a person confirmed it. New building work also needs a good score of the building detector. |
| Some | One of the two: both satellites, two methods, or two periods. |
| Weak | One method and one period, or water, a river bed or a shore, or images from different times of the year, where the season can look like change. |

The level counts evidence. It is not a probability, and it has not been measured against ground truth. “Likely new construction” needs the building detector and radar, “Possible new construction” is the building detector alone. A hollow number on the map means weak evidence. White lines in the pictures show the edge of the change.

**See it sharp** under the pictures of a change opens high-resolution photographs of the same spot from Esri, before and after. They load only after your click, and Esri then sees your internet address and the place.

**It is real** or **Not real** under the pictures stores your decision. A rejected change leaves the list.

The bar under the map shows the changes of each year by kind, in the colours of the buttons above the map.

## The assistant

Open **Assistant** in the panel and write what you want, for example:

- Show building changes in Jammu since 2020
- Which parts changed most?
- Compare them with 2022
- Find similar changes elsewhere
- Predict growth for the next 3 years
- Monitor this every month
- Investigate this change
- Make a report

A greeting gets an answer at once, and so does a question such as "what changed here?": the short answer about the place on the map. "Here", "this" and "them" mean the chosen area, the open change, or the changes that were just shown. The assistant runs the real tools and shows the state of each one: working, running in the background, done, not done, or failed. It asks before it starts regular checks or a long analysis of a large area. If a place was never analysed, it says so instead of saying that nothing changed. You can close the page while work is running. Only you can see your conversations.

It understands English. For a place with a common name it says which one it took.

The page **Ask** is the same conversation with more room. After "How many building changes are in Jammu?" you can go on with "and water?", "what about Mysuru" or "only 2023". Numbers are counted in the database, so they need no AI model. Questions about prices, safety, owners or permits are refused, because satellites do not show them.

## On a slow computer

**Settings > Speed mode > Lightweight** loads smaller map pictures, leaves out animations and asks the server less often. The results are the same. GeoPulse chooses it by itself on weak computers and slow lines. Without the AI model everything works except its written explanations. The model needs about 6 GB of memory for itself.

## Reading the results

- **Priority, 0 to 100**, is an order for looking. It counts size, how often the change was seen, how many methods agree and how strong the signal is. It does not measure damage.
- **Start of a change** is a range between two images, because the satellite does not see every day.
- **Predictions** are always marked as such. The 80 % range is as important as the number.
- **Building detector**: about 3 of 10 flagged pixels were labelled buildings in the test. It misses small houses.
- **Radar** shows that the surface became rougher or smoother, not what it is.

- **Did it stay?** on the page of a change: *normal yearly cycle*, *it lasted*, *it went back*, or *not checked*. Harvest and dry seasons look like change, so this matters most for plants and water. **Read 5 years of images**, under Forecast, finds out.

## Projects

**Projects** in the menu lists yours. The owner can:

| Button | Effect |
|---|---|
| Copy or move (beside an area) | Takes the area to another project with its analyses, changes, history and reports. Monitoring has to be switched on again there. |
| Export everything | One ZIP file with open formats: tables, GeoJSON, GeoTIFF, pictures, reports |
| Archive | Nobody can open the project. It is kept until you decide. |
| Delete | The project goes to the trash. You can restore it for 30 days. |
| Remove now | Only for a project in the trash. You type its name, and it cannot be brought back. |

## Predictions

The page shows built-up land with a map of the most likely places, and the amount of crops, trees, water, grass and bare ground. In the test on past years, buildings, crops and bare ground could be predicted better than "nothing changes". Trees, water and grass could not. For these the page shows today's amount with its usual ups and downs and says why. More than three years ahead is untested.

## Regular checks

Under **Monitoring** each area has **Rules**:

- from which priority an alert is sent,
- whether the agent investigates the most important change by itself, and from which priority,
- whether a report is made after a check with an alert.

An alert says what changed, where, and why it ranks high. **History** shows every check, also the ones without new images. **Suggestions** lists what stands out in all analysed areas: a year with unusually much change, areas that change a lot but are not watched, important changes nobody has looked at. Every suggestion shows its numbers. Nothing starts until you press a button.

## Large areas

Choose a country or draw a region. The panel says how many parts it needs. One server cannot analyse a whole country in useful time: the assistant refuses more than 20,000 km² and asks for a smaller area.

## Common questions

- **No images?** Clouds, polar night or open sea. Use a longer period or radar.
- **Too many small changes?** Raise the priority in **Filters**.
- **Is it proof?** No. It shows that something changed and when. Check important cases with a visit or with sharper images.
- **Viewer accounts** can look at everything, but cannot start work.
