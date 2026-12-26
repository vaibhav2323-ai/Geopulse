# GeoPulse web application

Next.js 16, React 19, TypeScript, Tailwind CSS 4 and MapLibre GL. It is built as a static site, which the GeoPulse server delivers itself. It contains no analysis code: every number comes from the API in `../terramind_api`.

```bash
npm ci
npm run dev                                       # http://localhost:3000, expects the API at http://localhost:8000
npm run build                                     # writes out/
npm run typecheck && npm run lint && npm test
```

For development, allow the dev server on the API side: `TERRAMIND_CORS_ORIGINS=http://localhost:3000`.

Browser tests use a server with synthetic images. Start it from the repository root after `npm run build`, then run the tests here:

```bash
python tests/e2e/serve_synthetic.py --port 8765 --seed
npm run test:e2e                                  # Chrome path: CHROME_PATH, default /usr/bin/google-chrome
```

| Folder | Content |
|---|---|
| `src/app/` | routes |
| `src/views/` | one component per page |
| `src/components/` | maps, charts, navigation, forms |
| `src/lib/` | API client, types, formats, glossary (`help.ts`), export descriptions (`exports.ts`) |
| `tests/` | unit and browser tests |
| `demo/` | builds a saved copy of the app that can be looked at without a server |
