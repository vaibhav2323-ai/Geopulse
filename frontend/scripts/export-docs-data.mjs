// Writes the glossary and export descriptions used by the UI to JSON (docs/api/_docs_data.json), so that
// docs/guide/GLOSSARY.md is generated from the same text the interface shows.
import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

function load(file) {
  const src = fs.readFileSync(file, "utf8");
  const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
  const m = { exports: {} };
  new Function("module", "exports", "require", js)(m, m.exports, () => ({}));
  return m.exports;
}
const out = { help: load("src/lib/help.ts").HELP, exports: load("src/lib/exports.ts").EXPORT_INFO };
fs.writeFileSync(path.resolve(process.argv[2] || "docs-data.json"), JSON.stringify(out, null, 1));
console.log("terms:", Object.keys(out.help).length, "exports:", Object.keys(out.exports).length);
