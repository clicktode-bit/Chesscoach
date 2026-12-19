// Loads a web/ module with CHESSCOM_ART forced to true or false, with just enough fake browser to import it.
import { mkdtempSync, readdirSync, rmSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import assert from "node:assert/strict";

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..", "web");
const copies = {};
process.on("exit", () => Object.values(copies).forEach((d) => rmSync(d, { recursive: true, force: true })));

// A fresh copy of web/*.js per edition (the module cache is keyed by path), outside webtests/.
function copyFor(art) {
  if (copies[art]) return copies[art];
  const dir = mkdtempSync(join(tmpdir(), `webtests-${art}-`));
  writeFileSync(join(dir, "package.json"), '{"type":"module"}');
  for (const f of readdirSync(WEB).filter((n) => n.endsWith(".js"))) {
    let src = readFileSync(join(WEB, f), "utf8");
    if (f === "edition.js") {
      const next = src.replace(/export const CHESSCOM_ART = (true|false);/, `export const CHESSCOM_ART = ${art};`);
      assert.match(next, new RegExp(`export const CHESSCOM_ART = ${art};`));
      src = next;
    }
    writeFileSync(join(dir, f), src);
  }
  return (copies[art] = dir);
}

// Just the DOM that h(), the chart code and the module imports touch.
class Node_ {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.style = {}; this.className = ""; this.listeners = {}; this.clientWidth = 600; }
  append(...kids) { this.children.push(...kids); }
  replaceChildren(...kids) { this.children = kids; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  getBoundingClientRect() { return { left: 0 }; }
}
function installFakeBrowser() {
  globalThis.Node = Node_;
  globalThis.window = { addEventListener() {}, matchMedia: () => ({ matches: false }) };
  globalThis.document = {
    createElement: (tag) => new Node_(tag),
    createElementNS: (_ns, tag) => new Node_(tag),
    createTextNode: (text) => ({ text }),
  };
  globalThis.ResizeObserver = class { constructor(cb) { this.cb = cb; } observe() { this.cb(); } };
}

export async function loadWeb(file, art) {
  installFakeBrowser();
  const mod = await import(pathToFileURL(join(copyFor(art), file)).href);
  const edition = await import(pathToFileURL(join(copyFor(art), "edition.js")).href);
  assert.equal(edition.CHESSCOM_ART, art); // the rewrite really took effect
  return mod;
}

// All nodes under `node` with this tag, in order.
export function findAll(node, tag, out = []) {
  if (node.tag === tag) out.push(node);
  for (const c of node.children || []) findAll(c, tag, out);
  return out;
}
