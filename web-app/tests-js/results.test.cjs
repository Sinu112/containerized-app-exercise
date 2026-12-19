'use strict';

const assert = require('node:assert/strict');
const { test } = require('node:test');
const { createApp } = require('./app-harness.cjs');

const CBC_SOURCE = 'https://medlineplus.gov/lab-tests/complete-blood-count-cbc/';
const RANGE_SOURCE = 'https://medlineplus.gov/lab-tests/how-to-understand-your-lab-results/';

function legacySummary() {
  const rows = [
    ['WBC', 'White blood cells', '12.8', 'K/uL', '4', '11', 'above_range'],
    ['RBC', 'Red blood cells', '4.70', 'M/uL', '4', '5.2', 'within_range'],
    ['HGB', 'Hemoglobin', '10.8', 'g/dL', '12', '16', 'below_range'],
    ['HCT', 'Hematocrit', '41', '%', '36', '46', 'within_range'],
    ['MCV', 'Mean corpuscular volume', '87.2', 'fL', '80', '100', 'within_range'],
    ['PLT', 'Platelets', '245', 'K/uL', '150', '400', 'within_range']
  ];
  return {
    items: rows.map(([code, name, value, unit, reference_low, reference_high, status]) => ({
      code, name, value, unit, reference_low, reference_high, status,
      explanation: `The original explanation for ${code}.`,
      comparison: `Compared with the checked range for ${code}.`,
      source_url: CBC_SOURCE
    })),
    counts: { within_range: 4, above_range: 1, below_range: 1, needs_review: 0 },
    note: 'Reference ranges alone do not determine a diagnosis.',
    source_url: RANGE_SOURCE
  };
}

function readerSummary() {
  const summary = legacySummary();
  summary.reader_version = 2;
  summary.overview = {
    headline: 'Two measurements deserve a closer look.',
    text: 'WBC is above and HGB is below the ranges you checked. Read the related measurements together.',
    focus_codes: ['WBC', 'HGB'], missing_codes: []
  };
  summary.reading_groups = [{
    title: 'Oxygen transport and red-cell size', codes: ['RBC', 'HGB', 'HCT', 'MCV'],
    explanation: 'These four readings describe different aspects of the red blood cells.',
    limitation: 'A combination of readings cannot establish its cause.', source_url: CBC_SOURCE
  }];
  summary.items[2].reading_note = 'This hemoglobin value is below this report’s lower bound.';
  summary.items[2].limitation = 'This value does not identify why hemoglobin is lower.';
  summary.questions = [{
    text: 'How does the lower hemoglobin compare with my previous results?',
    reason: 'Your confirmed HGB is below the printed range.', codes: ['HGB']
  }];
  summary.sources = [
    { title: 'Complete Blood Count: MedlinePlus', url: CBC_SOURCE },
    { title: 'Understanding lab results: MedlinePlus', url: RANGE_SOURCE }
  ];
  return summary;
}

function descendants(node, predicate) {
  return [node, ...(node.children || []).flatMap(child => descendants(child, predicate))]
    .filter(predicate);
}

function withClass(node, name) {
  return descendants(node, element => element.classList?.contains(name));
}

async function openSavedReport(summary) {
  const app = await createApp({ scans: [{
    id: 'reviewed-fixture', filename: 'synthetic-cbc.jpg', status: 'completed',
    source: 'sample', created_at: '2026-12-16T12:00:00Z',
    image_url: '/api/scans/reviewed-fixture/image',
    result: { observations: [] },
    review: { confirmed_at: '2026-12-16T12:01:00Z', observations: [] }, summary
  }] });
  // Open a saved reading through the real history click handler and renderActive.
  await app.node('.history-open').click();
  assert.equal(app.node('#active-report').hidden, false);
  assert.equal(app.node('#step-understand').classList.contains('current'), true);
  return app.node('#report-content');
}

test('v2 saved readings show report-specific overview, related groups and their limits', async () => {
  const summary = readerSummary();
  const content = await openSavedReport(summary);
  const overview = withClass(content, 'reader-overview');
  assert.equal(overview.length, 1);
  assert.ok(overview[0].textContent.includes(summary.overview.headline));
  assert.ok(overview[0].textContent.includes(summary.overview.text));
  const groups = withClass(content, 'reading-group');
  assert.equal(groups.length, 1);
  for (const field of ['title', 'explanation', 'limitation']) {
    assert.ok(groups[0].textContent.includes(summary.reading_groups[0][field]));
  }
  assert.equal(withClass(content, 'metric-card').length, 6);
});

test('v2 cards retain their measurement and show notes, limits, contextual questions and sources', async () => {
  const summary = readerSummary();
  const content = await openSavedReport(summary);
  assert.ok(withClass(content, 'metric-reading-note').some(node => node.textContent.includes(summary.items[2].reading_note)));
  assert.ok(withClass(content, 'metric-limitation').some(node => node.textContent.includes(summary.items[2].limitation)));
  const questions = withClass(content, 'care-question');
  assert.equal(questions.length, 1);
  assert.ok(questions[0].textContent.includes(summary.questions[0].text));
  assert.ok(questions[0].textContent.includes(summary.questions[0].reason));
  const sources = withClass(content, 'reader-sources');
  assert.equal(sources.length, 1);
  const links = descendants(sources[0], node => node.tagName === 'a');
  for (const source of summary.sources) {
    assert.ok(links.some(link => link.href === source.url && link.textContent.includes(source.title)));
  }
  assert.ok(content.textContent.includes('10.8'));
  assert.ok(content.textContent.includes('Below range'));
});

test('legacy saved summaries still show six cards, counts, original explanations and photo', async () => {
  const summary = legacySummary();
  const content = await openSavedReport(summary);
  assert.equal(withClass(content, 'metric-card').length, 6);
  for (const item of summary.items) {
    assert.ok(content.textContent.includes(item.explanation));
    assert.ok(content.textContent.includes(item.comparison));
  }
  const counts = withClass(content, 'count-chip').map(node => node.textContent);
  assert.ok(counts.some(text => text.startsWith('4') && text.includes('within report range')));
  assert.ok(counts.some(text => text.startsWith('2') && text.includes('outside report range')));
  assert.ok(content.textContent.includes(summary.note));
  assert.ok(content.textContent.includes('Review details'));
  assert.ok(descendants(content, node => node.tagName === 'img')
    .some(node => node.src === '/api/scans/reviewed-fixture/image'));
});

test('report prose remains literal text and untrusted source URLs cannot become active links', async () => {
  const summary = readerSummary();
  const hostile = '<img src=x onerror="globalThis.reportInjected=true">';
  summary.overview.headline = hostile;
  summary.overview.text = hostile;
  summary.reading_groups[0].explanation = hostile;
  summary.reading_groups[0].limitation = hostile;
  summary.reading_groups[0].source_url = 'javascript:alert(1)';
  summary.items[2].reading_note = hostile;
  summary.items[2].limitation = hostile;
  summary.questions[0].text = hostile;
  summary.questions[0].reason = hostile;
  summary.sources = [{ title: hostile, url: 'javascript:alert(1)' }];
  const content = await openSavedReport(summary);
  assert.ok(content.textContent.includes(hostile), 'Report text should remain visible as literal characters.');
  assert.deepEqual(descendants(content, node => node.htmlWrites?.length > 0), []);
  assert.equal(descendants(content, node => node.tagName === 'script').length, 0);
  for (const link of descendants(content, node => node.tagName === 'a')) {
    assert.match(link.href, /^https:\/\/medlineplus\.gov\//);
  }
});

test('zero remains visible while incomplete and absent measurements stay unresolved', async () => {
  const summary = {
    reader_version: 2,
    items: [{ code: 'WBC', value: 0, unit: '', reference_low: null,
      reference_high: null, status: 'needs_review',
      comparison: 'A reported unit and range are still needed.' }],
    counts: { within_range: 0, above_range: 0, below_range: 0, needs_review: 6 }
  };
  const content = await openSavedReport(summary);
  const cards = withClass(content, 'metric-card');
  assert.equal(cards.length, 6);
  assert.equal(withClass(cards[0], 'metric-value')[0].textContent, '0');
  assert.equal(withClass(cards[1], 'metric-value')[0].textContent, '—');
  assert.ok(cards.every(card => card.textContent.includes('Needs a check')));
  assert.ok(cards.every(card => card.textContent.includes('Reference range: not available')));
  assert.equal(withClass(content, 'range-visual').length, 0);
  assert.ok(withClass(content, 'count-chip').some(node => node.textContent.includes('6') && node.textContent.includes('need more detail')));
});
