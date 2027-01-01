# When something is wrong: what to do

For the person who runs a GeoPulse server. Keep this page where you can read it while the server is off.

## Signs to take seriously

- The audit log (Administration, Security) shows many `login_failed`, `access_denied` or `rate_limited` lines from one address or for one account.
- A `login` at a time or from an address that its owner does not know. Every person sees the own open sign-ins under Settings.
- A new administrator, changed rights or an invitation that nobody can explain: `user_created`, `user_changed`.
- Work that nobody started, a full disk, or an unusual load under Administration, System health.

## First hour

1. **Write down the time and what you saw.** Do not delete anything.
2. **Limit the harm.** One account: Administration, Users, "Sign out everywhere", then switch the account off. The whole server: `docker compose stop web` closes the door to the internet and keeps the data and the logs.
3. **Keep the evidence.** Copy the server log (`docker compose logs --no-color > incident.log`) and make a backup now: `docker compose exec api python scripts/backup.py`. Keep both outside of the server.
4. **Find out what was touched.** The audit log has the name, the time, the action and for refused requests the address. Each change record keeps its own history of decisions.

## Changing what may be known to others

| What | How |
|---|---|
| One password | The person changes it under Settings. This ends all other sign-ins. |
| Every sign-in | Administration, Users, "Sign out everywhere" for each account, or delete the rows of `gp_sessions` while the server is stopped |
| Open invitations | Administration, Invitations, withdraw |
| `GEOPULSE_ADMIN_PASSWORD` in `.env` | Only used for the first start. Remove it afterwards |
| Mail password, `CDSE_*`, `OHSOME_API_KEY`, `GEOPULSE_LLM_KEY` | Make new ones with the service, write them into `.env`, `docker compose up -d` |
| Password of PostgreSQL | `ALTER ROLE ... PASSWORD`, then `GEOPULSE_DATABASE_URL` |
| A key that was committed to Git | Make a new one at once. Removing it from the history does not help, because others may have copied it |

## Going back to a good state

1. Install the newest version, or the last one you trust (`git checkout <tag>`, `docker compose up -d --build`).
2. Restore the last good backup into an empty folder first and open it there. The steps are in the [deployment guide](DEPLOYMENT_GUIDE.md).
3. Compare the number of accounts, projects and changes with what you expect, then switch over.

## Afterwards

- Tell the people whose data may have been seen: what, when, and what they should do. Your country may ask you to report it to an authority within a short time, in the European Union within 72 hours and in India to CERT-In within 6 hours for listed kinds. Ask somebody who knows the law.
- Write down the cause, what worked, and what you change. Add a test when the cause was in the code.

## What GeoPulse does not do

No second factor, no alarm outside of the server unless `GEOPULSE_ALERT_EMAIL` or `GEOPULSE_ALERT_WEBHOOK` is set, and no protection against somebody with administrator rights on the machine.
