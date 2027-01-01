# Limitations (version 1.6.0)

## What is tested and what is not

| Question | State |
|---|---|
| Does it run anywhere in the world? | Tested in 20 places on all continents, and images checked at 120 random points on land. |
| Is the new-building network exact? | Measured on 15 areas with outlines drawn by people. Outside these areas, and in the four study regions, its accuracy is **not known**. |
| Are vegetation, water and radar changes correct? | **Only partly known.** There are no labels drawn by people. Season or lasting was compared with maps of other groups on 58 places ([results](../../experiments/accuracy_1_4/RESULTS.md)). These maps come from satellites too. Water that comes and goes was named rightly in only half of 255 cases, and lost forest in 4 of 10 on average over places. |
| Are changes linked to the right event? | Measured for buildings and construction sites: on 20 new areas 78 % of the links were right, and 4 of 10 sites were still split. Not measured for vegetation, water and radar. |
| Do event forecasts hold? | Measured in the four study regions, on places with enough images. |
| Does the growth prediction hold? | How much: measured on past years in 40 places on six continents. Where: in the four study regions only. Both against yearly maps made by a model, not against a survey. |
| Can other land cover be predicted? | Crops and bare ground better than "nothing changes" in 48 places. Trees, water, wetland and grass not. Where trees will disappear could not be predicted better than with a simple rule, so there is no such map. |
| Does the assistant understand requests? | Without the AI model it answered 81 % of 26 sentences it had never seen ([1.6](../reports/V1_6_REPORT.md)). All test sentences were written by an AI model, not by real users. |
| Are the AI texts right? | Numbers, dates and sources are checked by rule for every sentence. A small sample was also read, by an AI model and not by an independent person. |

Working in a place does not mean that the result there was checked.

## Satellite images
- One pixel is 10 m. Small houses, narrow roads and single trees cannot be seen reliably.
- Clouds, smoke and polar night can hide a place for weeks or months.
- The start of a change is only known as a range between two images.
- Harvest, dry seasons, floods, snow and low sun look like change. Compare the same months of different years.
- Radar shows that a surface became rougher, wetter or higher. It does not say what it is. Wind, tides and ships change the echo of open water, so radar events on rivers and bays often mean nothing lasting. On farmland, another crop than last year is enough for a radar signal. GeoPulse marks most of these cases by itself, but on new regions 2 % of unchanged fields still showed a change without a mark.
- "Same in an earlier year" on a radar change is a hint. The same check also marks about one in six cells of really new buildings, so these changes are ranked lower but not removed.
- "It lasted" on water needs a look at the pictures, and "went back" on forest only means that the place is green again, mostly with grass and shrubs.
- Of each image pair and signal the largest patches become events: 40, or one for each km² of the area and eight for each km² for building marks, if that is more. Smaller patches beyond that are not stored. The change maps and area sums contain all pixels.
- "All of it was scanned" means that the methods ran on every part. It does not mean that every change was found.
- A change in a river bed or on a shore counts as weak evidence. The check uses yearly land-cover maps up to 2025, which have errors of their own, and its limits were set on the river of one town, Jammu. Real work in a river bed, for example a new bridge or a dam, is ranked too low, and a few sand banks are still listed as building work.
- A whole-city scan stores the changes, not the pictures. Pictures are read again from the archive when somebody opens a change, which needs the internet.
- The sharp pictures come from a service of Esri. Their dates are the dates of the source photographs, which can be years apart, and many places have only few versions. Nothing is measured in them.

## Neural network
- It misses most small houses: it found 13 % of new buildings under 150 m² and 51 % of those over 400 m².
- It looks for new buildings only. It finds about 3 of 10 labelled pixels, and about 3 of 10 pixels it flags are labelled.
- It finds little where houses are small or scattered.
- The score is not a probability.

## Events
- Sites that are close together can end up in one event, and one site can end up in several. No rule we tried could repair this by itself: of two building events up to 60 m apart only 56 % are one site. The page of a change lists such neighbours, and a person decides.
- An event is limited to 1,500 m across, so a very large project becomes several events.
- An event keeps the name of its first signal. An event called "new construction" can consist mostly of radar patches, and its area is the area of all its patches together. The event page lists every patch with its detector.

## Forecasts and predictions
- They continue the past. New projects, laws, disasters or plans are not known to them.
- One year ahead the event forecast is only a little better than "the same as last year".
- The 80 % range of the growth prediction was too narrow for fast-growing Navi Mumbai, and the prediction was worse than "no change" in Thane Creek.
- In 40 other places the 80 % range of built-up land held in 77 % of the tests. In 10 of the 40 "nothing changes" would have been closer.
- The outlook for crops, trees and grass has much noise from the yearly maps, which confuse these classes.
- Predictions for 5 years ahead could not be tested, because the maps only go back to 2017.

## AI texts
- The language model is small (4 billion parameters) so that it runs without a graphics card. Its wording can be clumsy or say more than the evidence does.
- The rule check finds wrong numbers, dates and sources. It also removes sentences whose direction does not fit the numbers ("rose from 5 to 3") or that tell years backwards. It does not find every wrong word.
- The agent can miss that two sources disagree. In the Akurdi test it called a place "open land before" although the land-cover map already showed buildings. Read the evidence list under the text.
- An investigation reads the full history of the two main changes only.
- It cannot know who did something or why. Reasons are always marked as possible.
- It understands English best.

## Assistant and automation
- The assistant can misunderstand a sentence. It shows which tool ran and for which place and years, so check this line.
- A place name that exists several times is taken as the best known one. The reply names it.
- "Similar" means alike in kind, size, duration and season. It does not mean the same cause.
- Priority and "unusual" are rules on stored numbers. They cannot know what matters to you.
- Suggestions cover only areas that were analysed. Nobody looks at the rest of the world.

## System
- PDF reports contain Latin, Greek and Cyrillic letters only. Place names in Hindi, Arabic or Chinese letters can appear as empty boxes in the PDF; the web page shows them correctly.
- Everybody on the server who may see shared data sees the shared workspace.
- Several web servers need PostgreSQL. They were tested on one computer with simulated machines, not on several real ones. On one machine PostgreSQL is slower than SQLite.
- The security tests were written by the same developer as the code. Nobody independent has audited the application.
- On two processor cores a short AI answer took one minute and the model needed 6.2 GB of memory. A computer with 4 GB can run everything except the AI model.
- Large areas of many thousands of km² need hours or days on one server.
- The first online place search and the background map come from OpenStreetMap servers, which allow light use only.
