# Protocol for the event engine of version 1.3, written before any tuning

Date: 2027-01-01. Committed before the first new setting was tried and before the new test areas were downloaded.

## Question
Can one rule for construction sites lower fragmentation **and** wrong merging at the same time, compared with version 1.2
("distance, site, 80 m")? Accuracy alone is not enough to accept a change.

## Data
| Set | Use | Seen before |
|---|---|---|
| SMART, 25 regions (`smart.pkl`) | development: choose the rule and its settings | yes, in every earlier study |
| SpaceNet 7, 60 areas (`sn7.pkl`) | check that the building setting does not get worse | yes |
| SMART, 20 windows (`final.pkl`) | reported for comparison only, run once | **yes, used by two earlier studies**, so not a clean test |
| SMART, new windows (`unseen`) | the test that decides, run once after the settings are fixed | no. Not downloaded, drawn or read before this file was committed |

New windows: regions of the secondary SMART dataset in order of their number of positive sites, 10 by 10 km around the site with most
neighbours, at least 250 km from every region of the 25 and the 20 and from each other, the first 20 that qualify and have enough clear
scenes. Images, detector (`fold2.pt`), patch rules and labels are those of `experiments/linking_study`, unchanged.

## Measures, per method
- **Accuracy**: association accuracy, mean over areas.
- **Fragmented**: share of labelled places seen on two or more dates that end in more than one event.
- **Mixed**: share of events with a labelled place that also hold detections of another place or of no place, from another date.
- **Continuity**: for places seen on two or more dates, the share of their detections that sit in the event holding most of them.
- **Purity**: for events that hold a labelled place, the share of their detections that belong to the event's main place (unclear patches left out).

Differences on the test set get 95 % intervals from 2,000 bootstrap draws of areas, paired between methods.

## Rules that may be tried, on the development set only
1. A distance limit that grows with patch size (adaptive spatial threshold).
2. A limit that shrinks with the time since the event was last seen (temporal continuity).
3. Joining two events when a later patch lies close to both (events that grow together), with its own limit.
4. Protection of neighbours: no joining when both events already have their own separate history.
5. Overlap, shape and growth agreement as additional conditions.
6. Separate limits for weak and strong patches.

Selection: five folds of whole region groups (regions closer than 250 km stay together). A rule is a candidate only when, on the
development set, fragmentation is lower and mixing is not higher than in 1.2. Among candidates the one with the lowest sum of both wins; within
0.005 the simpler rule is taken.

## Decision, fixed now
The new rule becomes the site setting only if on the unseen windows fragmentation and mixing are both not worse than 1.2 and at least one
is better with an interval that excludes zero. Otherwise 1.2 stays and the result is reported as a failure. The building setting
changes only if nothing gets worse on SpaceNet 7.
