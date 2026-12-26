# Security and privacy audit

Date: 26 December 2026. Scope: all files of this repository and its git history: the public history of the prototype and the local development history of the later versions. How the application itself protects data is described in [SECURITY.md](SECURITY.md). This audit was made with tools and by reading; it is not a penetration test. That nothing was found does not prove that the application is secure.

## Result

No password, key, token or personal document was found in the files or in the history. Four points need attention before or after publication; they are listed at the end.

## What was checked

| Check | Method | Result |
|---|---|---|
| Secrets in files and history | Gitleaks 8.28.0 over all commits and branches; a second search for common key formats and assignments | no leaks; the only hits of the second search were variable names and test placeholders |
| `.env` and key files | List of all file names ever committed | none |
| `.env.example` | Read line by line | placeholders and empty values only |
| Names, email addresses, telephone numbers | Pattern search in files and changes | only `user@example.org` in a test |
| Text of the PDF documents in the history | Extracted and searched | instructions for passwords, but no real account data |
| Local paths | Pattern search | fixed paths of a build machine in the old research scripts, replaced by settings; they remain in the local development history |
| Image metadata | EXIF and text fields of all pictures | no location or personal data; embedded origin marks of an AI tool in seven charts of the linking study were removed; the pictures themselves are unchanged |
| Known problems in Python packages | `pip-audit` on the versions in the container image | published problems in Pillow 12.3; Pillow 13 is now required. One entry (CVE-2026-137940) names no corrected version; it concerns `ImageMath`, which GeoPulse does not use |
| Known problems in JavaScript packages | `npm audit` | 0 |
| Access without sign-in | Request to a protected route of the running server and of the container | refused with 401 |
| Container | Built and started | runs as a user without root rights |

## Licences and terms

Sources and terms of all data, models and libraries are in [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md); the question of the project's own licence is in [LICENSING.md](../LICENSING.md). No dataset is redistributed, apart from the place list, the land outline and the geoid grid, whose terms allow it.

## Points that need attention

1. **Email address in the public history.** Nine commits of the earlier prototype carry a personal email address as author. It is already public. It can only be removed by rewriting the history, which was not done. For future commits, GitHub offers a private `noreply` address under *Settings, Emails*.
2. **Trained networks.** They were trained on labels under CC BY-SA 4.0. The share-alike question is open.
3. **Map and place search servers.** The default OpenStreetMap servers allow light use only. A public site with many visitors needs another service.
4. **Settings to switch on at GitHub** after publication: secret scanning with push protection, Dependabot alerts and private vulnerability reports.
