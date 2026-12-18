// Node 22 runs `node --test webtests` by loading the folder as a module, so this loads every test file.
import { readdirSync } from "node:fs";
for (const f of readdirSync(new URL(".", import.meta.url)).filter((n) => n.endsWith(".test.mjs")).sort()) await import(`./${f}`);
