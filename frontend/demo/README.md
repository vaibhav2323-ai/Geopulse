# Saved copy of the app for a private web page

The screens are the ones in `src/`. Only the edges are replaced: `api.ts` answers from saved files instead of a server, `nav.tsx` replaces the Next.js
router, `maplibre.ts` puts saved satellite pictures under the map. Nothing can be started or changed in this copy, and it says so.

`data/` is not in the repository. `missing` requests are written to the browser console as `MISSING <path>`.
Build: `npx vite build --config demo/vite.config.mts`
