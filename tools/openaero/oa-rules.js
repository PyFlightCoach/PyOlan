#!/usr/bin/env node
// Headless OpenAero sequence rule checks, for PyOlan's port of the rules worker
// (pyolan.openaero_rules) and the Aresti unknown generator.
//
//   node oa-rules.js OA_ROOT --file cases.json
//
// cases.json is a list of {"rules": "CIVA", "category": "Unlimited",
// "program": "Unknown1", "text": "OLAN sequence"}. For each case OpenAero loads the
// rules, reads the text in Form B and runs its own rules worker; the output lists
// the sequence text as OpenAero rebuilt it, the rules it loaded, every figure's
// aresti numbers, K (with the rules' K) and check line, and the alert messages.
//
// Unlike oa-trace.js, the rules worker runs: its source (the Blob OpenAero
// builds) is evaluated in its own context and messages are passed both ways. The
// worker's indexedDB and its rule download from openaero.net are stubbed out, so
// it parses the rule files index.html loads, as OpenAero does offline.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { JSDOM, VirtualConsole } = require("jsdom");

const HARNESS_VERSION = "1";
const root = path.resolve(process.argv[2] || "");

function fakeIndexedDB() {
    const req = () => {
        const r = { result: undefined };
        setTimeout(() => r.onsuccess && r.onsuccess({ target: r }), 0);
        return r;
    };
    const db = { transaction: () => ({ objectStore: () => ({ get: req, put: req }) }) };
    return {
        open() {
            const r = { result: db };
            setTimeout(() => r.onsuccess && r.onsuccess({ target: r }), 0);
            return r;
        },
    };
}

class FakeXHR {
    open() {}
    send() { setTimeout(() => this.onerror && this.onerror(), 0); }
}

function makeWindow() {
    const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
    const srcs = [...html.matchAll(/<script src="([^"]+)"><\/script>/g)].map((m) => m[1]);
    const stripped = html.replace(/<script[\s\S]*?<\/script>/g, "");
    const errors = [];
    const virtualConsole = new VirtualConsole();
    virtualConsole.on("jsdomError", (e) => errors.push(String(e.message || e)));
    const dom = new JSDOM(stripped, { url: "http://localhost/", runScripts: "outside-only", pretendToBeVisual: true, virtualConsole });
    const w = dom.window;
    let workerSource = null;
    w.Blob = class { constructor(parts) { this.parts = parts; } };
    w.URL.createObjectURL = (blob) => {
        if (blob && blob.parts) workerSource = blob.parts.map(String).join("");
        return "blob:stub";
    };
    w.Worker = class {
        constructor() {
            const main = this;
            this.onmessage = null;
            const wctx = vm.createContext({
                console: { log: (...a) => process.env.OA_WLOG && process.stderr.write("W: " + a.join(" ").slice(0, 200) + "\n"), warn() {}, error: (...a) => errors.push("worker: " + a.join(" ")) },
                setTimeout, Promise, JSON, Math, Date, RegExp, Object, Array, String, parseInt, parseFloat, isNaN,
                indexedDB: fakeIndexedDB(),
                XMLHttpRequest: FakeXHR,
                postMessage: (m) => setTimeout(() => {
                    try { main.onmessage && main.onmessage({ data: structuredClone(m) }); }
                    catch (e) { errors.push("main: " + (e.stack || e)); }
                }, 0),
            });
            wctx.self = wctx;
            new vm.Script(workerSource, { filename: "rulesWorker" }).runInContext(wctx);
            this.ctx = wctx;
        }
        postMessage(m) {
            const data = structuredClone(m);
            setTimeout(() => {
                try { this.ctx.self.onmessage({ data }); }
                catch (e) { errors.push("worker: " + (e.stack || e)); }
            }, 0);
        }
        terminate() {}
    };
    w.matchMedia = w.matchMedia || (() => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }));
    w.alert = () => {};
    Object.defineProperty(w.HTMLElement.prototype, "innerText", { get() { return this.textContent; }, set(v) { this.textContent = v; }, configurable: true });
    const p = w.SVGElement.prototype;
    p.createSVGPoint = () => ({ x: 0, y: 0, matrixTransform() { return { x: 0, y: 0 }; } });
    p.getBBox = () => ({ x: 0, y: 0, width: 0, height: 0 });
    p.getScreenCTM = () => ({ inverse() { return this; }, a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 });
    p.getComputedTextLength = () => 0;
    w.HTMLCanvasElement.prototype.getContext = () => null;
    const ctx = dom.getInternalVMContext();
    const runScript = (code, name) => new vm.Script(code, { filename: name }).runInContext(ctx);
    const read = (f) => fs.readFileSync(f, "utf8").replace(/^﻿/, "");
    const addEL = w.document.addEventListener.bind(w.document);
    w.document.addEventListener = (type, ...rest) => (type === "DOMContentLoaded" ? undefined : addEL(type, ...rest));
    const mainDir = path.join(root, "js", "main");
    let mainDone = false;
    for (const src of srcs) {
        if (src.startsWith("js/main/")) {
            if (mainDone) continue;
            mainDone = true;
            const files = fs.readdirSync(mainDir).filter((f) => f.endsWith(".js")).sort();
            runScript(files.map((f) => read(path.join(mainDir, f))).join("\n;\n"), "js/main/*.js");
        } else {
            runScript(read(path.join(root, src)), src);
        }
    }
    runScript("doOnLoad()", "doOnLoad");
    // the worker's alert texts (OpenAero sends them when the language is set)
    // OpenAero loads its language file on demand; the worker needs the English texts
    const en = path.join(root, "components", "languages", "en.js");
    if (fs.existsSync(en)) runScript(read(en), "en.js");
    runScript("if (typeof lang !== 'undefined' && lang.en) Object.assign(OA.userText, lang.en);", "userText");
    runScript("rulesWorker.postMessage({ action: 'userText', language: 'en', userText: OA.userText })", "userText");
    return { dom, errors, exec: (c) => new vm.Script(c, { filename: "oa-rules" }).runInContext(ctx) };
}

async function settle(ms = 60) { await new Promise((r) => setTimeout(r, ms)); }

const SNAP = `JSON.stringify({
    sequence_text: OA.sequenceText.innerText,
    rules: $('rules').value, category: $('category').value, program: $('program').value,
    alerts: window.__ruleAlerts,
    figures: OA.figures.filter((f) => f.aresti).map((f) => ({
        string: f.string, aresti: f.aresti, k: f.k, checkLine: f.checkLine,
        entryAtt: f.entryAtt, exitAtt: f.exitAtt, entryDir: f.entryDir, exitDir: f.exitDir,
        additional: !!f.additional,
    })),
})`;

async function runCase(h, c) {
    h.dom.window.__case = c;
    h.exec(`(() => {
        alertBox = () => {}; confirmBox = () => {};
        OA.activeForm = 'B';
        const c = window.__case;
        $('rules').value = c.rules; changeCombo('rules');
        $('category').value = c.category; changeCombo('category');
        $('program').value = c.program; changeCombo('program');
    })()`);
    await settle();
    h.exec(`(() => {
        OA.sequenceText.innerText = window.__case.text;
        OA.activeSequence.text = '';
        checkSequenceChanged(true);
    })()`);
    await settle();
    // the rules worker's own alerts for the sequence as it now stands
    h.exec(`window.__ruleAlerts = null; checkRules((d) => { window.__ruleAlerts = d.alertMsgs; });`);
    for (let i = 0; i < 200 && h.exec("window.__ruleAlerts === null"); i++) await settle(10);
    return JSON.parse(h.exec(SNAP));
}

const asyncErrors = [];
process.on("unhandledRejection", (e) => asyncErrors.push(String(e && e.stack || e)));
process.on("uncaughtException", (e) => asyncErrors.push(String(e && e.stack || e)));

(async () => {
    const args = process.argv.slice(3);
    if (args[0] !== "--file") throw new Error("usage: oa-rules.js OA_ROOT --file cases.json");
    const cases = JSON.parse(fs.readFileSync(args[1], "utf8"));
    const h = makeWindow();
    await settle(200); // the worker parses the rule files
    const out = [];
    for (const c of cases) {
        asyncErrors.length = 0;
        try {
            const r = Object.assign({ input: c }, await runCase(h, c));
            if (asyncErrors.length) r.error = asyncErrors.join("\n");
            out.push(r);
        }
        catch (e) { out.push({ input: c, error: String(e.stack || e) }); }
    }
    if (process.env.OA_DEBUG) console.error(h.errors.join("\n"));
    h.dom.window.close();
    process.stdout.write(JSON.stringify({ harness_version: HARNESS_VERSION, cases: out }), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
