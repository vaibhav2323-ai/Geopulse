# AI answers: 1.3.0 against 1.4.0

Scripts: `ask_rules.py` (questions that the database answers), `agent.py` (investigations and questions in words). The expected fact of every case is computed from the stored data, not by a model.

## Where the time went in 1.3.0

Nearly all of it is the language model, and there the writing. Reading one token takes about 0.02 s and writing one about 0.15 s on 4 cores. Search, database and checks together take 0 to 3 s, search by meaning about 0.1 s. So only fewer calls and fewer tokens help.

## Questions about numbers (no language model)

| Questions | 1.3.0 right | 1.4.0 right | Time in 1.4.0 |
|---|---|---|---|
| the six examples of the owner | 1 | **6** | |
| 9 used while building the rules | 2 | **9** | |
| 20 held back, looked at once | 6 | **19** | 6 to 845 ms, all questions |

The 20 held-back questions were written by the same author as the rules, so real people will find wordings that are not understood. Such a question then goes to the language model as before.

## Questions in words and investigations

Same machine (4 cores, no graphics card), same model (Qwen3-4B, 4 threads), nothing else running, one run each.

| Questions in words | 1.3.0 | | | 1.4.0 | | |
|---|---|---|---|---|---|---|
| | seconds | tokens read / written | right fact | seconds | tokens read / written | right fact |
| Why did vegetation disappear in Hinjawadi? | 75 | 2,703 / 11 | no answer | 50 | 798 / 217 | yes |
| What does a radar signal say about new buildings? | 16 | 272 / 99 | yes | 18 | 282 / 97 | yes |
| What could explain the changes at the Navi Mumbai airport? | 92 | 1,908 / 390 | no | 55 | 861 / 173 | yes |
| How are the new buildings in Ulwe connected with the loss of vegetation? | 86 | 1,290 / 372 | yes | 50 | 821 / 175 | yes |
| **together** | **269** | | **2 of 4** | **172** | | **4 of 4** |

| Investigations | 1.3.0 seconds | calls, tokens read / written | first statement | 1.4.0 seconds | calls, tokens read / written | first statement |
|---|---|---|---|---|---|---|
| largest building change of an area | 222 | 3, 3,633 / 802 | 135 s | 137 | 1, 2,476 / 358 | 0.2 s |
| do radar and optical images agree | 198 | 2, 3,017 / 673 | 0.4 s | 132 | 1, 2,400 / 327 | 0.4 s |
| what happened here and how sure is it | 152 | 3, 1,118 / 840 | 81 s | 82 | 1, 446 / 423 | 0.0 s |
| **together** | **572** | | | **351** | | |
| year with the most vegetation loss | not repeated | | | 142 | 1, 2,799 / 354 | 0.1 s |
| has something similar happened elsewhere | not repeated | | | 112 | 1, 1,232 / 391 | 0.0 s |

Both versions name the right fact in all repeated investigations; 1.4.0 does so in all five.

- **Less time, not little time.** An investigation still takes one and a half to two and a half minutes. What a person sees at once are the counted facts; what comes later is the explanation.
- The same questions took 137 s in an earlier run of 1.4.0 with slightly different code. A difference below a fifth between two runs means nothing here.
- With 2 threads, the setting of 1.3.0, and other work on the machine, 1.3.0 took 550 s for the four questions and 408 s on average for an investigation. 1.4.0 therefore uses all cores by default (`LLM_THREADS`).
- "Right fact" means that the computed number, name or year is in the answer. Whether the explanation around it is useful was not judged by people.
- Some explanations are still clumsy or repeat the counted facts. Statements that do not agree with their evidence are left out, as before.
