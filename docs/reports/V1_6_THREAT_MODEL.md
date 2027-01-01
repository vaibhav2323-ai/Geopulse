# Threat model

What is protected: accounts and sessions, the areas and findings of private projects, the evidence (nobody may change it unseen), the keys of the server, and the computing time of a small machine.

```
browser ──https──> Caddy ──> FastAPI ──> SQLite file per project, or PostgreSQL
                               │ ──> worker (scans, reports)
                               │ ──> llama.cpp, same machine, no way out to the internet needed
                               └ ──> satellite archives, place names, alert addresses (outgoing)
```

| Who | Wants to | What stops it | Tested in |
|---|---|---|---|
| Stranger without account | read data, guess passwords, learn which names exist, use up the machine | session needed on every path, lock after wrong attempts, one answer for every kind of failure, limits on requests and sizes | `test_security.py`, `test_security_v16.py` |
| Signed-in person of another project | read or change a project by its number | role looked up on the server for every request; each project has its own database; files are found through the project only | same |
| Viewer | start work or edit | write paths need editor or analyst, also when the wish comes through the assistant | same |
| Editor | manage people, delete the project | owner only | same |
| Owner | reach other projects or the server | global role is separate | same |
| Administrator | (trusted) | every action is in the audit log. Can read the files of the server: known limit | |
| Somebody with a stolen password or cookie | stay in unseen | list of sessions, sign out everywhere, sessions end after days without use, rights are read again for every request, new password ends all others | same |
| Hostile file | crash the server, write outside its folder | size and pixel limits before unpacking, fixed list of formats, own file names | same |
| Hostile text in a name, a note or a document | make the AI do or say something | the AI only picks from a fixed list of tools; each tool checks its input and the rights of the person; actions need a yes; every claim is checked against the evidence | same, `test_assistant_v16.py` |
| Other web page in the same browser | send requests in the name of the person | SameSite cookie, origin check, no cross-origin access, no frames | same |
| Alert address pointing inside | reach the network of the server (SSRF) | public https only, checked again at the moment of connecting | same |

Not covered: a second factor, a hostile administrator, an attack on the machine itself, and attacks that only flood the line. No outside company has tested the system.
