# Staging server and test with real people

Nothing on this page has been done yet for version 1.4. It needs a second server and people, and both are the owner's decision. Everything else is prepared, so that a staging server takes about an hour and a first test about a week.

## 1. Staging server

A staging server is a second machine with its own address and its own data. The public site is not touched.

1. Take a machine like the public one: 4 cores, 16 GB memory, 60 GB disk. It is only needed for the days of the test. Ask for the price before you start it.
2. Install the version to be tested:
   ```bash
   git clone -b release-1.4 https://github.com/vaibhav2323-ai/Geopulse.git /opt/geopulse
   sudo bash /opt/geopulse/deploy/server_setup.sh            # or: server_setup.sh staging.your.domain
   ```
   Without a domain the script uses an address made of the IP number (`12-34-56-78.sslip.io`) and gets a real HTTPS certificate for it.
3. Check it from your own computer. `--write` also makes and removes a project, which is why it is for staging only:
   ```bash
   python scripts/smoke_test.py https://STAGING --user admin --write
   ```
4. Try the update with a copy of the real data: install the version that runs in public, copy one of its backups over (section 5 of the [deployment guide](DEPLOYMENT_GUIDE.md)), then run `deploy/update.sh` and `deploy/update.sh --back`.

| To check on staging | How | Good when |
|---|---|---|
| HTTPS and address | open the address on a phone that is not in your network | no warning |
| Sign-in and cookies | sign in, close the browser, open it again | still signed in, and signed out after *Sign out* |
| First visit | open it with an empty browser cache | map visible in under 4 seconds on a normal line |
| Real analysis | 5 x 5 km around a place you know | finished, pictures visible |
| Two people at once | two accounts analyse at the same time | both finish; neither sees the private project of the other |
| Restart | `sudo reboot` during an analysis | the site returns by itself and the analysis finishes |
| Backup | `docker compose exec backup python scripts/backup.py`, then restore it | same number of changes as before |
| Message on a problem | set `GEOPULSE_ALERT_EMAIL`, then `docker compose stop worker` for 5 minutes | one email when it starts, one when it ends |
| AI | one question with numbers, one with words, one investigation | numbers in about a second; the others as in the [measurements](../../experiments/ai_1_4/RESULTS.md) |

Watch **Administration** and **System health** for a week. Write down every sentence under "Needs attention".

## 2. Test with real people

**Who.** Five to eight people who did not build GeoPulse. At least two should know maps or satellite images, and at least two should not. At least two should use a phone.

**How.** One person at a time, 40 minutes, sharing their screen. Invite them with **Administration > Invite somebody**, role *analyst*, without access to the shared data. Read the tasks out, then stay quiet. Help only after three minutes, and write down that you helped.

| Nr | Task, read out as it is | Done when | Note the time |
|---|---|---|---|
| 1 | "Find out what changed near your home since 2020." | an analysis has started | until started |
| 2 | "Which of these changes is the largest? When did it happen?" | the right change and date are named | yes |
| 3 | "Do you believe it? How would you check?" | both pictures were opened | yes |
| 4 | "Which changes here may only be the season?" | the mark for doubt or *lasting / comes back every year* was found | yes |
| 5 | "Ask GeoPulse how many hectares were newly built." | the number is named | yes |
| 6 | "Mark one result that is wrong." | a change is rejected | yes |
| 7 | "Get told when something changes here again." | a monitoring check exists | yes |
| 8 | "Make a report that you could send to somebody." | the report is open | yes |

After the tasks ask, and write down the words as they were said:

1. What was hard?
2. What did you expect that was not there?
3. Which statement of GeoPulse did you not believe, and why?
4. Would you use it again? What for?
5. From 1 (very hard) to 7 (very easy): how was it overall?

**What to keep.** One line per person and task: `person number, device, task, done alone / with help / not done, seconds, what happened`. Use numbers, not names. Tell people before the start what you write down, and delete the recordings after the evaluation.

**What the results may say.** With five to eight people you find the largest problems. You cannot give percentages for all users. A problem that two people had is worth fixing first; one that made a person believe a wrong result comes before everything else.

**Human check of results.** While they work, people accept or reject changes. Those decisions are stored with the name of the account and can be exported. They are the only source of new, real labels. Do not fill gaps with answers of the AI.
