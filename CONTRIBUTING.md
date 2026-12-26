# Contributing

GeoPulse is a student project. Bug reports, corrections and questions are welcome as issues.

**Code from outside.** The project has no licence yet ([docs/LICENSING.md](docs/LICENSING.md)). Please open an issue before you write code, so that its terms are clear first.

## Reporting a problem

Give the version, how you started GeoPulse (Docker or not), what you did, what you expected and what happened. Add the last lines of the log. Remove passwords, keys and private addresses first.

**Security problems:** please do not describe them in a public issue. Use *Report a vulnerability* on the Security page of the repository if it is offered there; otherwise open an issue that only asks for a private contact.

## Setting up

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd frontend && npm ci && cd ..
```

## Before you propose a change

```bash
python -m pytest
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
```

- Add a test for a corrected error or a new function.
- After a change of the API or the glossary, run `node frontend/scripts/export-docs-data.mjs` and `python scripts/generate_reference_docs.py`.
- A database change is a new numbered step in `terramind/migrations.py`. Released steps are never edited.
- Do not commit `.env`, databases, satellite images, datasets or checkpoints.

## Research results

- Numbers in the documentation must come from a saved result file, with the script that made it.
- Report negative results and uncertainty as well. Do not change a test set after looking at its results; if a rule has to change, write the change and its reason into the protocol.
- Do not describe research prototypes as functions of the application.
