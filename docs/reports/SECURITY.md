# Security (version 1.9.0)

| Topic | What is in place |
|---|---|
| Sign-in | Every page and API path needs a session, except health and sign-in. Passwords are stored with scrypt and a random salt. Sessions are random tokens, stored only as a hash, sent in an HttpOnly, SameSite cookie. They end after 72 hours without use. Every person sees the own sign-ins and can end them. |
| Roles | Viewer: read. Analyst: run analyses, edit events and monitors. Admin: users, audit log, system page. |
| Private projects | Owner, editor or viewer per project, checked on the server for every request. Each project has its own database file. |
| Request limits | Per address; too many requests are answered with 429. |
| First account | From `GEOPULSE_ADMIN_USER` and `GEOPULSE_ADMIN_PASSWORD`, or in the browser with a one-time code from the server log. |
| Password guessing | Repeated wrong sign-ins for one name or address are blocked for a while. The answer is the same for a wrong name, a wrong password and a locked account. |
| Weak passwords | Fewer than 10 characters, the user name, and common passwords are refused. |
| Scripts on pages | Every page allows only its own scripts, named by their checksum (content security policy). Frames, camera and microphone are off. |
| Errors | People see a reference number. Paths, table names and addresses of other services are shown to administrators only. |
| Other sites | Requests that change data must come from the same site, also on a computer without sign-in. Cross-origin access is off unless `TERRAMIND_CORS_ORIGINS` is set. |
| Input | All request bodies are checked by schema: size of the area, number of points, dates, text length. |
| Uploads | Two pictures of at most 15 MB and 24 million pixels each, checked before they are unpacked, for five picture formats only. A request of more than 32 MB is refused before it is read. |
| Webhooks | Alert addresses must be public HTTPS addresses. Private and local addresses are refused, and the address is checked again at the moment of connecting. |
| Audit log | Sign-ins, refused requests, changes of people and started work, with filters for administrators. |
| Secrets | Only in `.env`, which git ignores. Never in logs, the database or the web app. |
| AI | The model runs on your server. No text is sent to an outside AI service: such an address is refused unless `GEOPULSE_AI_ALLOW_REMOTE=1`. Text in stored documents is treated as data, and the agent can only choose from a fixed list of checks. |
| Assistant | Runs with the rights of the signed-in user. A viewer cannot start work through it. Conversations belong to one user and cannot be opened by others, not even by admins in the app. Regular and long work needs a yes. |
| Reports | The report page is served with a policy that forbids scripts and outside content. The PDF writer cannot open files or web addresses. |
| Usage reports | ONNX Runtime, the library that runs the neural network, sends usage reports to Microsoft by default. GeoPulse switches this off (`ORT_DISABLE_TELEMETRY=1`). |
| HTTPS | Caddy gets and renews the certificate. The API port listens on the server itself only. |
| Containers | The app runs as a user without root rights, and no process can gain new ones. Packages have exact versions with checksums. |
| Backup | A daily copy of the database, seven are kept. Test a restore before you rely on it. |

## Before you open the server to others
1. Set a long admin password and the domain in `.env`.
2. Open only ports 80 and 443 (and SSH for yourself).
3. Create one account per person. Delete accounts that are not used.
4. Copy the backups to another machine.

## Known gaps
- There is no second factor and no single sign-on.
- The shared workspace is visible to everyone who may see shared data. Use a private project for anything else.
- An administrator can read the files of the server, also those of private projects.
- The system has not been tested by an outside security company. The attack tests in `tests/test_security.py` and `tests/test_security_v16.py` (every address without sign-in, other people's projects, about 800 hostile inputs, paths, cookies, sessions) were written and run by the developers themselves.
- Pillow 13.0.0 has a known fault in its formula function (CVE-2026-137940). GeoPulse does not use that function, and no corrected version was available on 1 January 2027.
