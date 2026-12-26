"""Regenerate docs/guide/GLOSSARY.md and docs/api/API_REFERENCE.md from the code.

    cd frontend && node scripts/export-docs-data.mjs ../docs/api/_docs_data.json && cd ..
    python scripts/generate_reference_docs.py

The glossary text is the same text the web interface shows in tooltips and on the Help page (frontend/src/lib/help.ts);
the API reference is generated from the FastAPI OpenAPI schema, so neither can drift from the implementation.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DOCS = ROOT / "docs"


def glossary(data: dict) -> str:
    lines = ["# GeoPulse glossary (version 1.1.0)", "",
             "Generated from `frontend/src/lib/help.ts`: the same definitions appear in the interface tooltips (ⓘ) and on the "
             "Help page. Every entry describes what the code computes; *Source* names the function.", ""]
    for key, e in sorted(data["help"].items(), key=lambda kv: kv[1]["term"].lower()):
        lines.append(f"## {e['term']}")
        lines.append(f"<a id=\"{key}\"></a>")
        lines.append("")
        lines.append(e["short"])
        if e.get("long"):
            lines += ["", e["long"]]
        if e.get("formula"):
            lines += ["", f"**Formula:** `{e['formula']}`"]
        if e.get("unit"):
            lines += ["", f"**Unit:** {e['unit']}"]
        if e.get("notProof"):
            lines += ["", f"**What it does not prove:** {e['notProof']}"]
        if e.get("source"):
            lines += ["", f"*Source:* `{e['source']}`"]
        lines.append("")
    return "\n".join(lines)


def _schema_name(s: dict) -> str:
    if not s:
        return ""
    if "$ref" in s:
        return s["$ref"].split("/")[-1]
    if s.get("type") == "array":
        return f"array of {_schema_name(s.get('items', {})) or 'items'}"
    if "anyOf" in s:
        return " | ".join(filter(None, (_schema_name(x) or x.get("type", "") for x in s["anyOf"])))
    return s.get("type", "")


def api_reference(spec: dict) -> str:
    out = ["# GeoPulse API reference (version 1.1.0)", "",
           "Generated from the FastAPI OpenAPI schema (`python scripts/generate_reference_docs.py`). The live, interactive "
           "version is served by the backend at **`/api/docs`** (Swagger UI) and the raw schema at `/api/openapi.json`.", "",
           "## Conventions", "",
           "- Base URL: the backend origin, e.g. `http://localhost:8000`. All paths start with `/api/`.",
           "- JSON in, JSON out, UTF-8. Dates are ISO `YYYY-MM-DD` (acquisition dates, UTC). Coordinates are WGS84 longitude, latitude.",
           "- Geometry inputs accept either `geometry` (GeoJSON Polygon / MultiPolygon / Feature / FeatureCollection) **or** `bbox` `[west, south, east, north]`.",
           "- Raster results are never returned as JSON: maps are PNG layers (`/layers/{file}`) with their WGS84 corner coordinates, "
           "and data rasters are GeoTIFF exports (`/exports/{file}`).",
           "- Long work runs as a **job**: `POST /api/investigations` answers `202` with a job; poll `GET /api/investigations/{id}` "
           "until `status` is `succeeded` or `failed` (`queued → running → succeeded | failed`; `interrupted` if the backend restarted).",
           "- Every path except `/api/health` and sign-in needs a session: `POST /api/auth/login` with `username` and `password` sets a cookie. Viewers can read; analysts can start jobs and edit; admins can manage users.",
           "- Lists are paginated with `page` (from 1) and `page_size`, and return `{items, total, page, page_size}`.",
           "- Every error has the same shape and an HTTP status that matches it:", "",
           "```json", '{"error": {"code": "insufficient_clear_imagery", "message": "Plain-language explanation.",',
           '           "hint": "What to change and try again.", "detail": "Technical detail for diagnostics."}}', "```", "",
           "| Code | HTTP | Meaning |", "|---|---|---|"]
    from terramind_api.errors import FRIENDLY
    status = {"invalid_input": "400 (422 for schema validation)", "not_found": 404, "conflict": 409, "authentication": "400/502", "provider_unreachable": 502,
              "unsupported_provider": 400, "busy": 429, "no_observations": 404, "processing_failed": 500}
    for code, v in FRIENDLY.items():
        msg = v[0] if isinstance(v, (list, tuple)) else (v.get("message") if isinstance(v, dict) else str(v))
        out.append(f"| `{code}` | {status.get(code, 'job error')} | {msg} |")
    out += ["", "Errors inside a job (e.g. not enough clear images) are stored on the job (`error`) instead of being returned "
            "as an HTTP error, because the request that started the job has already been answered.", ""]
    by_tag: dict[str, list] = {}
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            by_tag.setdefault((op.get("tags") or ["other"])[0], []).append((path, method.upper(), op))
    for tag, ops in by_tag.items():
        out += [f"## {tag.capitalize()}", ""]
        for path, method, op in ops:
            out.append(f"### `{method} {path}`")
            out.append("")
            doc = (op.get("description") or op.get("summary") or "").strip()
            if doc:
                out += [doc, ""]
            params = op.get("parameters", [])
            if params:
                out += ["| Parameter | In | Type | Required | Notes |", "|---|---|---|---|---|"]
                for p in params:
                    sch = p.get("schema", {})
                    notes = p.get("description", "")
                    if "default" in sch:
                        notes = (notes + f" Default `{sch['default']}`.").strip()
                    lim = [f"{k} {sch[k]}" for k in ("minimum", "maximum", "exclusiveMinimum") if k in sch]
                    if lim:
                        notes = (notes + " (" + ", ".join(lim) + ")").strip()
                    out.append(f"| `{p['name']}` | {p['in']} | {_schema_name(sch)} | {'yes' if p.get('required') else 'no'} | {notes} |")
                out.append("")
            body = op.get("requestBody", {}).get("content", {})
            for ctype, c in body.items():
                out += [f"Request body ({ctype}): `{_schema_name(c.get('schema', {}))}`", ""]
            codes = ", ".join(f"`{k}`" for k in op.get("responses", {}))
            out += [f"Responses: {codes}", ""]
    schemas = spec.get("components", {}).get("schemas", {})
    out += ["## Request and response models", ""]
    for name, s in schemas.items():
        if name.startswith("HTTPValidation") or name == "ValidationError" or "Body_" in name:
            continue
        out += [f"### {name}", ""]
        if s.get("description"):
            out += [s["description"].strip(), ""]
        props = s.get("properties", {})
        if props:
            req = set(s.get("required", []))
            out += ["| Field | Type | Required | Default / limits | Notes |", "|---|---|---|---|---|"]
            for f, p in props.items():
                lim = [f"{k} {p[k]}" for k in ("minimum", "maximum", "minLength", "maxLength", "exclusiveMinimum") if k in p]
                d = f"`{json.dumps(p['default'])}`" if "default" in p else ""
                out.append(f"| `{f}` | {_schema_name(p) or p.get('type', '')} | {'yes' if f in req else 'no'} | {' '.join(filter(None, [d] + lim))} | {p.get('description', '')} |")
            out.append("")
    return "\n".join(out)


def main() -> None:
    os.environ.setdefault("TERRAMIND_SERVE_FRONTEND", "0")
    data = json.loads((DOCS / "api" / "_docs_data.json").read_text(encoding="utf-8"))
    (DOCS / "guide" / "GLOSSARY.md").write_text(glossary(data), encoding="utf-8")
    from terramind_api.main import app
    (DOCS / "api" / "API_REFERENCE.md").write_text(api_reference(app.openapi()), encoding="utf-8")
    print("wrote docs/guide/GLOSSARY.md and docs/api/API_REFERENCE.md")


if __name__ == "__main__":
    main()
