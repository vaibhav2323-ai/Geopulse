# Protocol for Future AI-Assisted Extensions

This protocol is for a future ChatGPT, Claude or other AI assistant that receives this repository and the TerraMind handoff PDF.

## Required response format for every proposed enhancement

1. **User value:** What concrete user problem does it solve?
2. **Project alignment:** Which TerraMind capability does it advance?
3. **Evidence:** Which source, API docs, paper or user requirement supports the idea?
4. **Access and cost:** Free/paid, registration, rate limits, licensing, availability, account type, quotas and operational cost.
5. **Resolution and data fit:** Native GSD, sensor, acquisition schedule, spectral bands, coverage and suitability for the intended object/change.
6. **Technical design:** Modules/files to add or modify, request/response contract, storage schema and data provenance.
7. **Testing plan:** Unit, mocked API, live integration, ROI cases, failure scenarios and quality checks.
8. **Risks / caveats:** Domain shift, missing data, false positives, bias, security, privacy, cloud/compute, operational reliability.
9. **Success criterion:** Quantitative or observable acceptance criteria.
10. **Priority:** Essential now / valuable later / out of scope.

## Source and tool-use rules

- Browse official provider/API/policy documentation when details may change.
- Prefer primary sources (provider docs, mission specifications, publisher papers, dataset cards, license files).
- Cite source URLs and dates in project docs.
- A documented endpoint is not the same as a successful live request.
- A successful catalogue search is not the same as a downloadable product.
- A successful download is not the same as a valid/understood raster.
- Do not claim an ROI has data without querying it.
- Do not invent scene dates, image availability, price, accuracy, or product metadata.
- Never expose or request passwords, refresh tokens, API secrets or private files in chat. Use `.env` ignored by Git, Streamlit secrets or secret manager; document variable names only.
- Respect provider terms, rate limits, licence and attribution rules.

## Tool, browser and plugin guidance for future AI assistants

- Use filesystem/repository tools to inspect the actual code and documentation before editing. Use terminal/shell tools for compile checks, tests, dependency inspection and packaging.
- Use Python/GDAL/Rasterio/QGIS-compatible tools to inspect real raster files. Record CRS, dimensions, transform, nodata, band descriptions, scale/offset, native GSD and acquisition metadata before decoding or comparing a new provider's product.
- Use web/browser tools to verify current official provider documentation, collection availability, API schemas, pricing, licences, rate limits and product terms. Prefer official endpoints and primary sources over blogs or secondary summaries.
- Use external app connectors or plugins only when they materially help (for example, an authorized repository, storage or project-management integration). First discover which tools are actually available. Do not assume a plugin is installed or that it has access to the team's accounts.
- Installing a plugin, connecting an account, granting permissions or accessing private organizational data requires the user's explicit action/authorization. Never attempt to bypass this.
- Do not ask the user to paste provider passwords, access tokens, refresh tokens, private keys or secret configuration into chat. Use local hidden prompts, ignored environment files or approved secret managers. Ask the user to run credential-dependent checks locally and share only redacted outputs.
- If an AI environment has no network access, say so. Use mocked tests for deterministic code paths and mark live integration as unverified rather than fabricating success.

## Code-change rules

- Inspect the actual repository before editing.
- Avoid wholesale rewrites; preserve working behavior.
- Keep provider-specific logic in separate modules.
- Keep sensor-specific raster readers separate. Sentinel-2 and Landsat have different bands and metadata; radar is different again.
- Add tests for request formation, API errors, item normalization, file download, raster metadata and event persistence.
- Do not silently treat one sensor as another. Verify band identities and calibration from actual metadata.
- Maintain backward compatibility or document migrations.
- Update README, `docs/IMPLEMENTATION_STATUS.md`, `docs/ROADMAP.md`, `CHANGELOG.md` and `AI_HANDOFF.md` after changes.
- Keep `EVENT_SCHEMA_VERSION` in sync with event document changes and provide a migration.
- Run compile checks and all tests; report anything not run.

## Suggested AI session prompt

Use the up-to-date prompt in `AI_HANDOFF.md` §9 (v0.4.0). Summary of the state it describes: multi-date Sentinel-2/Landsat
discovery and analysis, a Change Event Engine with schema 1.0 in SQLite, land-cover/OSM context, Copernicus Data Space as second provider, a seven-section results view (overview with key
findings, interactive map with click inspection and playback, compare dates with swipe/difference/strength views,
statistics, area-wise insights, data sources & methods, image pairs) with dynamic legend tables, lazy tabs, and 86 offline
tests. The Bhoonidhi connector was removed in v0.4.0.

## Extension decision log

When another AI suggests a feature, add a row to a shared log before implementing:

| Date | Suggested feature | Evidence/source | Value | Access/cost | Dependencies | Decision | Owner | Acceptance test |
|---|---|---|---|---|---|---|---|---|
| YYYY-MM-DD | ... | ... | ... | ... | ... | Accept / defer / reject | ... | ... |

This lets the team incorporate useful ideas without changing the project direction arbitrarily.
