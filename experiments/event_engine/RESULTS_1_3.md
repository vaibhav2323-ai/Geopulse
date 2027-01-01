# Event engine, version 1.3: results

Protocol: `PROTOCOL_1_3.md`, committed before tuning. The settings were frozen in commit `e058dbb`, before the detector ran on the new areas.

## What was wrong in 1.2
1. **Events ended while building work rested.** A limit of 400 days closed an event; the next work on the same site began a new one.
2. **Two events that grew together were never joined.** 1.2 only noted "ambiguous" when one patch lay close to two events.
3. Joining needs a tighter limit: at 80 m neighbours were pulled in, which is where the wrong merges came from.

## The change (construction sites only)
| | 1.2 | 1.3 |
|---|---|---|
| Distance to an event | 80 m | 45 m |
| Longest pause | 400 days | 1,200 days |
| A patch that touches two events | goes to the nearer one | joins them, unless a person judged one of them or the joined event is too large |

Vegetation, water, radar and single buildings keep their rules. Tried on the development areas and **not** adopted, because they gave no gain over
a constant limit: limits that grow with patch size, limits that shrink with time, lower limits for weak patches, and a neighbour guard.

## Test on 20 areas that no earlier study used (run once)
| | 1.2 | 1.3 | Difference, 95 % interval |
|---|---|---|---|
| Accuracy | 0.703 | **0.777** | +0.038 to +0.119 |
| Places split over several events | 50.7 % | **40.0 %** | −18.5 to −3.4 points |
| Events that mix places | 10.7 % | **7.9 %** | −5.4 to −0.2 points |
| Continuity | 0.785 | 0.840 | |
| Purity | 0.938 | 0.957 | |
| Time per patch | 1.4 ms | 1.9 ms | slower |

By the rule fixed beforehand the change is adopted. Accuracy rose in 17 of 20 areas and fell in 3; splitting fell in 14 and rose in 6.
The interval for mixing only just excludes zero.

## The 20 areas of the earlier final test (seen before, comparison only)
Accuracy 0.670 to 0.756, split 58.6 % to 38.1 %, mixed 11.3 % to 9.6 % (this last interval includes zero).

## Buildings (SpaceNet 7, 60 areas)
A longer pause lowered splitting (21.3 to 18.6 %) but raised mixed events from 228 to 231, so by the protocol buildings keep 400 days.

## Limits
- Four of ten construction sites are still split. The labels mark whole sites that often change in parts far more than 45 m apart.
- Only construction has independent labels over time. For vegetation, water and radar events there are none, so those rules are not measured.
- The labels come from one program (IARPA SMART) and one detector network; other detectors may give other numbers.

Repeat: `python compare.py unseen.pkl --frozen --methods distance:site --out new.json`, then `python intervals.py unseen_1_2.json new.json`.
