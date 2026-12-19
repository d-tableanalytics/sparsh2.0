/* Checks on the TPSC in-app help (tpscHelpText.js).
   Plain node: npm test   (no test framework, no new dependencies) */
import assert from 'node:assert/strict';
import test from 'node:test';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  GLOSSARY, GUIDES, HELP, TIPS, WORKED_EXAMPLE, entryGuideStep, faqFor, setupGuideStep,
} from './tpscHelpText.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const PAGES = ['setup', 'entry', 'scorecard'];
const TIP_ID = /['"]((?:vertical|metric|node|rules|activate|entry|score)\.[A-Za-z]+)['"]/g;

const jsxFiles = (dir) => readdirSync(dir).flatMap((name) => {
  const p = join(dir, name);
  if (statSync(p).isDirectory()) return jsxFiles(p);
  return p.endsWith('.jsx') ? [p] : [];
});

const usedTipIds = () => {
  const used = new Map();
  jsxFiles(HERE).forEach((file) => {
    for (const [, id] of readFileSync(file, 'utf8').matchAll(TIP_ID)) used.set(id, file);
  });
  return used;
};

/* ── Tips ─────────────────────────────────────────────────── */

test('every tip a screen asks for exists', () => {
  const missing = [...usedTipIds()].filter(([id]) => !TIPS[id]).map(([id, f]) => `${id} (${f})`);
  assert.deepEqual(missing, []);
});

test('every tip is used by some screen', () => {
  const used = usedTipIds();
  assert.deepEqual(Object.keys(TIPS).filter((id) => !used.has(id)), []);
});

test('tips are short, complete sentences', () => {
  Object.entries(TIPS).forEach(([id, t]) => {
    assert.ok(t.text && t.text.trim() === t.text, `${id}: text missing or padded`);
    assert.ok(t.text.length <= 240, `${id}: text is ${t.text.length} chars; keep it under 240`);
    assert.match(t.text, /[.!?]$/, `${id}: text should end with a full stop`);
    if (t.example !== undefined) {
      assert.ok(t.example.trim().length > 0 && t.example.length <= 140, `${id}: example empty or over 140 chars`);
    }
  });
});

/* ── Guides ───────────────────────────────────────────────── */

test('each page has a guide with titled steps and a Help panel', () => {
  PAGES.forEach((page) => {
    const g = GUIDES[page];
    assert.ok(g.id && g.title && g.steps.length >= 3, `${page}: guide incomplete`);
    g.steps.forEach((s) => assert.ok(s.title && s.text, `${page}: step without title or text`));
    assert.equal(new Set(g.steps.map((s) => s.title)).size, g.steps.length, `${page}: duplicate step title`);
    assert.ok(HELP[page]?.title && HELP[page].sections.length, `${page}: no Help panel`);
    assert.ok(faqFor(page).length >= 2, `${page}: needs at least two questions`);
  });
  assert.equal(new Set(PAGES.map((p) => GUIDES[p].id)).size, PAGES.length, 'guide ids must differ (they key the hidden state)');
});

test('help panel sections are of a known kind and filled in', () => {
  const kinds = new Set(['text', 'list', 'steps', 'example', 'faq', 'glossary']);
  PAGES.forEach((page) => HELP[page].sections.forEach((s) => {
    assert.ok(kinds.has(s.kind), `${page}: unknown section kind ${s.kind}`);
    if (s.kind === 'text') assert.ok(s.paras.length, `${page}: empty text section`);
    if (s.kind === 'list') assert.ok(s.items.length, `${page}: empty list section`);
  }));
  assert.ok(GLOSSARY.every(([term, meaning]) => term && meaning));
});

test('setup guide follows the draft and the open tab', () => {
  assert.equal(setupGuideStep({ hasDraft: false, tab: 'rules' }), 0);
  assert.equal(setupGuideStep({ hasDraft: true, tab: 'verticals' }), 1);
  assert.equal(setupGuideStep({ hasDraft: true, tab: 'metrics' }), 2);
  assert.equal(setupGuideStep({ hasDraft: true, tab: 'tree' }), 3);
  assert.equal(setupGuideStep({ hasDraft: true, tab: 'rules' }), 4);
  assert.equal(setupGuideStep({ hasDraft: true, tab: 'versions' }), null);
});

test('entry guide follows the month', () => {
  const all = GUIDES.entry.steps.length;
  assert.equal(entryGuideStep({ hasSetup: false, locked: false, dirty: false, missing: 0 }), null);
  assert.equal(entryGuideStep({ hasSetup: true, locked: true, dirty: false, missing: 3 }), all);
  assert.equal(entryGuideStep({ hasSetup: true, locked: false, dirty: true, missing: 3 }), 3);
  assert.equal(entryGuideStep({ hasSetup: true, locked: false, dirty: false, missing: 3 }), 2);
  assert.equal(entryGuideStep({ hasSetup: true, locked: false, dirty: false, missing: 0 }), 5);
  assert.equal(GUIDES.entry.steps[3].title, 'Save');
  assert.equal(GUIDES.entry.steps[2].title, 'Enter values');
  assert.equal(GUIDES.entry.steps[5].title, 'Publish');
});

/* ── Worked example: the printed numbers must add up ─────── */

test('worked example arithmetic is right', () => {
  const avg = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;
  const kpi = ([8, 16, 8, 16, 24].reduce((a, b) => a + b, 0) / 90) * 100;
  const cola = avg([80, 70, 75]);              // Accountability NA: left out
  const orm = avg([kpi, cola]);
  const other = avg([90, 70, 80, 85, 75]);
  const tpsc = avg([orm, other]);
  const shown = Object.fromEntries(WORKED_EXAMPLE.rows.map((r) => [r.label, Number(r.result)]));
  assert.equal(shown['KPI Score'], kpi);
  assert.equal(shown['COLA / OD Score'], cola);
  assert.equal(shown['ORM Score'], orm);
  assert.equal(shown['Other Score'], other);
  assert.equal(shown['Team Productivity Score'], tpsc);
  assert.match(WORKED_EXAMPLE.note, new RegExp(String(avg([80, 70, 75, 0]))));
});
