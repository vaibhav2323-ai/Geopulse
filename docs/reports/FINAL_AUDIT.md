# Final audit

Date: 26 December 2026. This page sums up the review of the repository before publication: what was checked, what was changed, and what is still open. Details are in the [verification report](VERIFICATION_REPORT.md) and the [security and privacy audit](SECURITY_AUDIT.md).

## What was changed

| Area | Change |
|---|---|
| README | Rewritten in plainer words and shortened. It now has a table that says how far each function was tested |
| Use of AI | New page [AI_USE.md](../AI_USE.md). It separates the models inside GeoPulse from the AI tool used during development, and says what the records do not show |
| Owner and credits | One owner is named in [CITATION.cff](../../CITATION.cff). All four authors stay named where the thesis is cited there. The README has no section on credits, citation or licence; see [AI_USE.md](../AI_USE.md), [LICENSING.md](../LICENSING.md) and [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md) |
| Names in the application | Messages and reports still used the old working name TerraMind in places. They now say GeoPulse; the Python packages keep their old name so that nothing breaks |
| Dependencies | Pillow raised to version 13, because version 12.3 has published security problems |
| Setup guides | The cloud and public-server guides now say that they were not tried on a real server. The stated Python versions are the tested ones |
| Old scripts | `four_roi_validation.py` was written before the sign-in existed; it now says how it can be run |
| Browser tests | Repaired; they could not run any more since the sign-in was added |
| Removed | Embedded origin marks of an AI tool in seven charts (the use of AI is stated in [AI_USE.md](../AI_USE.md)), an unused start page, a screenshot script that no longer worked, and a leftover tag in the demo page |

No method, threshold, trained model or research result was changed.

## Author information

- The four names are spelled the same everywhere.
- **The order differs between documents.** The thesis has Langoo, Pardeshi, Gabale, Tudamwar. The journal paper, its copyright form and the slides have Langoo, Pardeshi, Tudamwar, Gabale. The records do not show which one is right. This repository follows the thesis where it cites the thesis.
- **Contributors.** Vaibhav Langoo, the owner, states that the other three thesis authors did not write any of the code. The project records neither confirm nor contradict this. The repository therefore names one owner and no further code contributors.

## Use of AI

The statement is based on the marks in the local development history and on the project documents. It cannot say how much code was checked or changed by hand, or how much AI was used for the first prototype. The team has to add this if it is needed.

## Still open

1. **Licence.** The project has none yet, so others may read the code but not reuse it. [LICENSING.md](../LICENSING.md) explains what has to be agreed first.
2. **Trained networks.** They were trained on labels under CC BY-SA 4.0. Whether they must carry the same licence is an open question.
3. **Institute.** The records do not show whether the institute has rules for publishing student projects.
4. **Public server.** Never tested, and neither were real mail servers, webhooks, Windows, macOS, ARM64 or browsers other than Chrome.
5. **Accuracy.** The limits of the method are described in [LIMITATIONS.md](../research/LIMITATIONS.md). They were not changed by this review.
6. **Personal email address.** It is in the first public commits and stays there unless the history is rewritten.
