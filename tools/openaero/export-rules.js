// Export OpenAero's sequence rule files as the rules worker reads them.
//
//   node export-rules.js <openaero dir> <out.json>
//
// Each file is evaluated as OpenAero's rules worker does (new Function with a
// local `rules` array), so the lines are exactly the strings OpenAero parses:
// comments gone, JavaScript escapes resolved. The worker concatenates rules.js and
// the rule files; pyolan.openaero_rules does the same with the files kept here.
'use strict';
const fs = require('fs');
const path = require('path');

const [oaDir, out] = process.argv.slice(2);
if (!oaDir || !out) {
  console.error('usage: node export-rules.js <openaero dir> <out.json>');
  process.exit(2);
}

// rules.js holds the groups and conversions every rule set uses; the others are the
// rule sets the Aresti unknown generator supports.
const FILES = ['rules.js', 'rules-civa.js', 'rules-iac.js', 'rules-imac.js'];

const files = {};
for (const name of FILES) {
  const text = fs.readFileSync(path.join(oaDir, 'data', 'rules', name), 'utf8').replace(/^﻿/, '');
  // eslint-disable-next-line no-new-func
  files[name] = new Function(`"use strict"; const rules=[]; ${text}; return rules;`)();
}

const sha = fs.existsSync(path.join(oaDir, '.openaero-sha'))
  ? fs.readFileSync(path.join(oaDir, '.openaero-sha'), 'utf8').trim()
  : null;

fs.writeFileSync(out, JSON.stringify({
  source: { repository: 'OpenAero/main', revision: sha, directory: 'data/rules', order: FILES },
  files,
}, null, 1) + '\n');
console.log(`${out}: ${FILES.map((f) => `${f} ${files[f].length}`).join(', ')}`);
