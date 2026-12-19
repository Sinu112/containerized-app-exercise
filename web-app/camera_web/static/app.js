'use strict';

const $ = (selector) => document.querySelector(selector);
const METRICS = [
  { code: 'WBC', name: 'White blood cells', explanation: 'White blood cells are part of your immune system. They help your body respond to infections and other illnesses.' },
  { code: 'RBC', name: 'Red blood cells', explanation: 'Red blood cells carry oxygen from your lungs to the rest of your body. This count measures how many are in your blood.' },
  { code: 'HGB', name: 'Hemoglobin', explanation: 'Hemoglobin is the protein inside red blood cells that carries oxygen. This reading measures its concentration in your blood.' },
  { code: 'HCT', name: 'Hematocrit', explanation: 'Hematocrit is the proportion of your blood made up of red blood cells. It is usually shown as a percentage.' },
  { code: 'MCV', name: 'Mean corpuscular volume', explanation: 'MCV describes the average size of your red blood cells. Your care team reads it alongside other blood count measurements.' },
  { code: 'PLT', name: 'Platelets', explanation: 'Platelets are small cell fragments that help form clots to stop bleeding. This reading measures how many are in your blood.' }
];
const CBC_SOURCE = 'https://medlineplus.gov/lab-tests/complete-blood-count-cbc/';
const STATUS_LABELS = { within_range: 'Within range', above_range: 'Above range', below_range: 'Below range', needs_review: 'Needs a check' };
const state = { scans: [], samples: [], activeId: null, activeSignature: '', historySignature: '', file: null, fileSource: 'upload', previewUrl: null, busyToken: null, sequence: 0, cameraStream: null, cameraStarting: false, cameraVersion: 0, draftById: new Map(), editingReview: false, refreshing: false, page: 'new', serverReachable: true };

function el(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined && content !== null) node.textContent = String(content);
  return node;
}

function icon(name) {
  const paths = {
    document: 'M7 3h7l4 4v14H5V3h2Zm7 0v5h4M8 12h7M8 16h7',
    info: 'M12 11v6M12 7v1',
    check: 'm5 12 4 4L19 6',
    history: 'M4 11a8 8 0 1 1 2 7M4 5v6h6M12 7v5l3 2'
  };
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  if (name === 'info') {
    const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    circle.setAttribute('cx', '12'); circle.setAttribute('cy', '12'); circle.setAttribute('r', '9'); svg.append(circle);
  }
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', paths[name] || paths.document); svg.append(path);
  return svg;
}

function setStatus(message, isError = false) {
  const node = $('#status');
  node.textContent = message;
  node.hidden = !message;
  node.classList.toggle('error', isError);
  const workspaceStatus = $('#workspace-status');
  if (workspaceStatus) {
    workspaceStatus.textContent = message;
    workspaceStatus.hidden = !message || state.page === 'new';
    workspaceStatus.classList.toggle('error', isError);
  }
}

function syncControls() {
  const busy = state.busyToken !== null;
  $('#submit').disabled = busy || !state.file;
  $('#choose-photo').disabled = busy;
  $('#phone-camera').disabled = busy;
  $('#remove-file').disabled = busy;
  $('#start-camera').disabled = busy || state.cameraStarting || Boolean(state.cameraStream);
  $('#capture').disabled = busy || state.cameraStarting || !state.cameraStream;
  $('#stop-camera').disabled = !state.cameraStream && !state.cameraStarting;
  $('#delete-active').disabled = busy;
  $('#back-to-upload').disabled = busy;
  document.querySelectorAll('.sample-card, .delete-report, [data-edit-review]').forEach(button => { button.disabled = busy; });
  const confirmation = $('#review-checked');
  const confirmButton = $('#confirm-review');
  if (confirmButton) confirmButton.disabled = busy || !confirmation?.checked;
  document.querySelectorAll('#review-form input').forEach(input => { input.disabled = busy; });
}

function claimBusy() {
  if (state.busyToken !== null) return null;
  const token = ++state.sequence;
  state.busyToken = token;
  syncControls();
  return token;
}

function releaseBusy(token) {
  if (state.busyToken !== token) return;
  state.busyToken = null;
  syncControls();
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  if (response.status === 204) return null;
  let data;
  try { data = await response.json(); } catch (_error) { throw new Error('The server could not complete that request. Please try again.'); }
  if (!response.ok) throw new Error(data.error || data.message || 'Something went wrong. Please try again.');
  return data;
}

function scanFromResponse(data) { return data.scan || data; }
function prettyDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
}
function isDemo(scan) { return scan.source === 'sample' || scan.source === 'demo' || Boolean(scan.sample_id); }
function sourceLabel(scan) { return isDemo(scan) ? 'FICTIONAL DEMO REPORT' : scan.source === 'camera' ? 'CAMERA CAPTURE' : 'UPLOADED REPORT'; }
function scanStatus(scan) {
  if (scan.status === 'completed') return scan.review && scan.summary ? ['Reading ready', 'within_range'] : ['Check details', 'review'];
  if (scan.status === 'failed') return ['Could not read', 'failed'];
  return scan.status === 'processing' ? ['Reading photo', 'processing'] : ['In the queue', 'processing'];
}
function pill(text, kind) { return el('span', `pill ${kind}`, text); }
function sourceLink(url, label = 'MedlinePlus · Learn more ↗') {
  let target = CBC_SOURCE;
  try {
    const parsed = new URL(url || CBC_SOURCE);
    if (parsed.protocol === 'https:' && parsed.hostname === 'medlineplus.gov') target = parsed.href;
  } catch (_error) { /* Keep the verified educational source. */ }
  const link = el('a', 'source-link', label);
  link.href = target; link.target = '_blank'; link.rel = 'noopener noreferrer';
  return link;
}

function changePage(page, updateHash = true) {
  const selected = ['new', 'history', 'guide'].includes(page) ? page : 'new';
  state.page = selected;
  const workspaceStatus = $('#workspace-status');
  if (workspaceStatus) workspaceStatus.hidden = selected === 'new' || !workspaceStatus.textContent;
  document.querySelectorAll('.page').forEach(section => { section.hidden = section.id !== `page-${selected}`; });
  document.querySelectorAll('[data-page]').forEach(link => {
    const active = link.dataset.page === selected;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  });
  if (selected !== 'new') releaseCamera();
  if (updateHash && location.hash !== `#${selected}`) window.history.replaceState(null, '', `#${selected}`);
}

function setStep(index) {
  ['upload', 'review', 'understand'].forEach((name, position) => {
    const item = $(`#step-${name}`);
    item.classList.toggle('current', position === index);
    item.classList.toggle('done', position < index);
    if (position === index) item.setAttribute('aria-current', 'step'); else item.removeAttribute('aria-current');
  });
}

function showIntake() {
  state.activeId = null;
  state.activeSignature = '';
  state.editingReview = false;
  $('#intake-view').hidden = false;
  $('#active-report').hidden = true;
  setStep(0);
  setStatus('');
  changePage('new');
}

function updateScan(scan) {
  const index = state.scans.findIndex(item => item.id === scan.id);
  if (index === -1) state.scans.unshift(scan); else state.scans[index] = scan;
  renderHistory();
}

function openScan(id) {
  state.activeId = id;
  state.activeSignature = '';
  state.editingReview = false;
  releaseCamera();
  changePage('new');
  setStatus('');
  renderActive(true);
  $('#active-report').scrollIntoView({ block: 'start', behavior: 'smooth' });
}

function renderHistory() {
  $('#history-count').textContent = state.scans.length;
  const signature = JSON.stringify(state.scans.map(scan => [scan.id, scan.status, scan.review?.confirmed_at, scan.filename, scan.error]));
  if (signature === state.historySignature) return;
  state.historySignature = signature;
  const container = $('#history');
  container.replaceChildren();
  if (!state.scans.length) {
    const empty = el('div', 'history-empty');
    empty.append(icon('history'), el('h2', '', 'A fresh start.'), el('p', '', 'Your reports will appear here after you add your first photo.'));
    const button = el('button', 'button primary', 'Read a report'); button.type = 'button'; button.addEventListener('click', showIntake); empty.append(button); container.append(empty); return;
  }
  state.scans.forEach(scan => {
    const card = el('article', 'card history-card');
    const open = el('button', 'history-open'); open.type = 'button'; open.setAttribute('aria-label', `Open ${scan.filename || 'report'}`);
    const imageWrap = el('div', 'history-image'); const image = el('img'); image.src = scan.image_url; image.alt = ''; image.loading = 'lazy'; imageWrap.append(image);
    const [label, kind] = scanStatus(scan);
    open.append(imageWrap, pill(label, kind), el('h3', '', scan.filename || 'Blood count report'), el('p', '', prettyDate(scan.created_at)));
    open.addEventListener('click', () => openScan(scan.id));
    const footer = el('div', 'history-card-footer');
    footer.append(el('span', '', isDemo(scan) ? 'Fictional demo' : scan.source === 'camera' ? 'Camera photo' : 'Uploaded photo'));
    const remove = el('button', 'text-button destructive delete-report', 'Delete'); remove.type = 'button'; remove.setAttribute('aria-label', `Delete ${scan.filename || 'report'}`); remove.addEventListener('click', () => deleteScan(scan.id)); footer.append(remove);
    card.append(open, footer); container.append(card);
  });
  syncControls();
}

function renderSamples() {
  const container = $('#samples'); container.replaceChildren();
  if (!state.samples.length) { container.append(el('p', 'helper', 'Example reports are unavailable right now. You can still add a photo above.')); return; }
  state.samples.forEach(sample => {
    const card = el('button', 'sample-card'); card.type = 'button'; card.dataset.sampleId = sample.id;
    const mark = el('span', 'sample-icon'); mark.append(icon('document'));
    const copy = el('div', 'sample-copy'); copy.append(el('h3', '', sample.title), el('p', '', sample.description), el('span', '', 'FICTIONAL SAMPLE · TRY IT'));
    card.append(mark, copy, el('span', 'sample-arrow', '↗'));
    card.addEventListener('click', () => loadSample(sample.id)); container.append(card);
  });
  syncControls();
}

async function loadSample(id) {
  const token = claimBusy(); if (token === null) return;
  releaseCamera();
  setStatus('Adding your fictional example report…');
  try {
    const scan = scanFromResponse(await api(`/api/samples/${encodeURIComponent(id)}`, { method: 'POST' }));
    updateScan(scan); openScan(scan.id);
  } catch (error) { setStatus(error.message, true); }
  finally { releaseBusy(token); }
}

function originalPanel(scan) {
  const panel = el('aside', 'card original-panel');
  const heading = el('div', 'panel-heading'); heading.append(el('h3', '', 'Original report'));
  const link = el('a', '', 'Open full image ↗'); link.href = scan.image_url; link.target = '_blank'; link.rel = 'noopener noreferrer'; heading.append(link);
  const imageWrap = el('div', 'report-image-wrap'); const image = el('img', 'report-image'); image.src = scan.image_url; image.alt = 'Original blood count report. Use this image to check the recognized readings.'; imageWrap.append(image);
  panel.append(heading, imageWrap, el('p', 'helper', isDemo(scan) ? 'This is a fictional report created for demonstration. All names and readings are synthetic.' : 'Check each value, decimal point, unit, and range against this image.'));
  return panel;
}

function createDraft(scan) {
  if (state.draftById.has(scan.id)) return state.draftById.get(scan.id);
  const reviewed = scan.review?.observations;
  const observations = reviewed || scan.result?.observations || [];
  const rows = METRICS.map(metric => {
    const matches = observations.filter(item => String(item.code).toUpperCase() === metric.code);
    const ambiguous = matches.length > 1;
    const observation = matches.length === 1 ? matches[0] : {};
    return { code: metric.code, value: String(observation.value ?? ''), unit: String(observation.unit ?? ''), reference_low: String(observation.reference_low ?? ''), reference_high: String(observation.reference_high ?? ''), needs_review: ambiguous || !matches.length || Boolean(observation.needs_review), ambiguous };
  });
  const draft = { observations: rows, checked: false };
  state.draftById.set(scan.id, draft);
  return draft;
}

function referenceRangeIssue(row) {
  const low = row.reference_low.trim();
  const high = row.reference_high.trim();
  // Match the server's accepted decimal format without changing either reading.
  const decimal = /^\d{1,9}(?:\.\d{1,4})?$/;
  if (!decimal.test(low) || !decimal.test(high) || Number(low) < Number(high)) return '';
  return `${row.code} range needs checking: low ${low} must be below high ${high}. Check both bounds and decimal points against the original photo. If a bound is unreadable, leave that field blank; this metric will stay unresolved.`;
}

function renderReview(scan, container) {
  const draft = createDraft(scan);
  const grid = el('div', 'review-grid'); grid.append(originalPanel(scan));
  const panel = el('section', 'card review-panel');
  panel.append(el('div', 'section-kicker', '02 / CHECK THE DETAILS'), el('h2', '', 'A quick check makes a difference.'), el('p', 'helper', 'Photo recognition can miss a digit or a decimal. Compare these details with the original, then correct anything that needs it. Leave unreadable or missing fields blank.'));
  const warnings = [];
  const recognized = scan.result?.observations || [];
  if (!recognized.some(item => item.value !== null && item.value !== undefined && item.value !== '')) warnings.push('No readable blood count values were found. You can enter them from the original report, or try a clearer photo.');
  if (draft.observations.some(item => item.ambiguous)) warnings.push('More than one reading was found for a metric. Its fields are blank so you can copy the correct row from the original.');
  if (Array.isArray(scan.result?.warnings)) scan.result.warnings.forEach(warning => { if (typeof warning === 'string' && !warnings.includes(warning)) warnings.push(warning); });
  if (warnings.length) {
    const warning = el('div', 'review-warning'); warning.append(icon('info')); const list = el('ul'); warnings.forEach(text => list.append(el('li', '', text))); warning.append(list); panel.append(warning);
  }
  const form = el('form'); form.id = 'review-form';
  const fields = el('div', 'metric-fields');
  const rangeChecks = [];
  draft.observations.forEach(row => {
    const metric = METRICS.find(item => item.code === row.code);
    const wrapper = el('div', 'metric-row'); const label = el('div', 'metric-label'); label.append(el('strong', '', metric.code), el('span', '', metric.name));
    if (row.needs_review || !row.value || !row.reference_low || !row.reference_high) label.append(el('span', 'manual-chip', row.ambiguous ? 'Check original' : 'Needs a check'));
    wrapper.append(label);
    const rangeInputs = {};
    const rangeMessage = el('p', 'range-error');
    rangeMessage.id = `range-error-${row.code}`;
    rangeMessage.setAttribute('aria-live', 'polite');
    rangeMessage.setAttribute('aria-atomic', 'true');
    rangeMessage.hidden = true;
    const checkRange = () => {
      const message = referenceRangeIssue(row);
      rangeMessage.textContent = message;
      rangeMessage.hidden = !message;
      wrapper.classList.toggle('has-range-error', Boolean(message));
      Object.values(rangeInputs).forEach(input => {
        if (message) {
          input.setAttribute('aria-invalid', 'true');
          input.setAttribute('aria-describedby', rangeMessage.id);
        } else {
          input.removeAttribute('aria-invalid');
          input.removeAttribute('aria-describedby');
        }
      });
      return message ? rangeInputs.reference_low : null;
    };
    [ ['value', 'VALUE', 'e.g. 7.2'], ['unit', 'UNIT', 'As printed'], ['reference_low', 'RANGE LOW', 'Optional'], ['reference_high', 'RANGE HIGH', 'Optional'] ].forEach(([key, title, placeholder]) => {
      const field = el('label', 'field'); const input = el('input');
      input.type = 'text'; input.id = `field-${row.code}-${key}`; input.name = `${row.code}_${key}`; input.value = row[key]; input.autocomplete = 'off'; input.spellcheck = false; input.placeholder = placeholder; input.maxLength = key === 'unit' ? 40 : 30;
      if (key !== 'unit') input.inputMode = 'decimal';
      input.setAttribute('aria-label', `${metric.name} ${title.toLowerCase()}`);
      if (key === 'reference_low' || key === 'reference_high') rangeInputs[key] = input;
      input.addEventListener('input', () => {
        row[key] = input.value;
        draft.checked = false;
        const checked = $('#review-checked'); if (checked) checked.checked = false;
        const error = $('#review-error'); if (error) error.textContent = '';
        checkRange();
        syncControls();
      });
      field.append(el('span', '', title), input); wrapper.append(field);
    });
    wrapper.append(rangeMessage);
    checkRange();
    rangeChecks.push(checkRange);
    fields.append(wrapper);
  });
  form.append(fields);
  const raw = el('details', 'raw-ocr'); raw.append(el('summary', '', 'View recognized text'), el('pre', '', scan.result?.raw_text || 'No text was recognized.')); form.append(raw);
  const confirmLabel = el('label', 'review-confirm'); const checked = el('input'); checked.type = 'checkbox'; checked.id = 'review-checked'; checked.checked = draft.checked;
  checked.addEventListener('change', () => { draft.checked = checked.checked; syncControls(); });
  confirmLabel.append(checked, el('span', '', 'I checked these values, units and ranges against the original report.')); form.append(confirmLabel);
  const actions = el('div', 'confirm-actions'); actions.append(el('p', 'helper', 'Only ranges printed on your report will be used. Missing details stay unresolved.'));
  const confirm = el('button', 'button primary', 'Explain these results →'); confirm.type = 'submit'; confirm.id = 'confirm-review'; confirm.disabled = !draft.checked; actions.append(confirm); form.append(actions);
  const error = el('p', 'error-inline'); error.id = 'review-error'; error.setAttribute('role', 'alert'); form.append(error);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const invalidRanges = rangeChecks.map(checkRange => checkRange()).filter(Boolean);
    if (invalidRanges.length) {
      error.textContent = 'Check the highlighted reference range against the photo, or leave an unreadable bound blank. Then confirm your checked details again.';
      draft.checked = false;
      checked.checked = false;
      syncControls();
      const firstInvalid = invalidRanges[0];
      firstInvalid.focus({ preventScroll: true });
      firstInvalid.closest('.metric-row').scrollIntoView({ block: 'center', behavior: 'smooth' });
      return;
    }
    if (!draft.checked) return;
    const token = claimBusy(); if (token === null) return;
    error.textContent = ''; confirm.textContent = 'Preparing your reading…';
    try {
      const observations = draft.observations.map(({ code, value, unit, reference_low, reference_high }) => ({ code, value: value.trim(), unit: unit.trim(), reference_low: reference_low.trim(), reference_high: reference_high.trim() }));
      const updated = scanFromResponse(await api(`/api/scans/${encodeURIComponent(scan.id)}/review`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirmed: true, observations }) }));
      state.editingReview = false; state.draftById.delete(scan.id); updateScan(updated); renderActive(true); $('#active-report').scrollIntoView({ block: 'start', behavior: 'smooth' });
    } catch (caught) { error.textContent = caught.message; }
    finally { releaseBusy(token); if (confirm.isConnected) confirm.textContent = 'Explain these results →'; }
  });
  panel.append(form); grid.append(panel); container.append(grid);
}

function rangeText(item) {
  const low = item.reference_low; const high = item.reference_high;
  if (low === null || low === undefined || low === '' || high === null || high === undefined || high === '') return 'Reference range: not available';
  return `Report range: ${low}–${high} ${item.unit || ''}`.trim();
}

function readingText(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function readingCodes(value) {
  if (!Array.isArray(value)) return [];
  return [...new Set(value.filter(code => METRICS.some(metric => metric.code === code)))];
}

function codeTags(codes, className = 'reading-code-tags') {
  const tags = el('div', className);
  readingCodes(codes).forEach(code => tags.append(el('span', '', code)));
  return tags;
}

function renderResults(scan, container) {
  const summary = scan.summary || {};
  const items = Array.isArray(summary.items) ? summary.items.filter(item => item && typeof item === 'object') : [];
  const counts = summary.counts || {};
  const narrative = summary.overview && typeof summary.overview === 'object' ? summary.overview : {};
  const groups = Array.isArray(summary.reading_groups) ? summary.reading_groups.filter(group => group && readingText(group.title) && readingText(group.explanation)) : [];
  const questions = Array.isArray(summary.questions) ? summary.questions.filter(question => question && readingText(question.text)) : [];
  const sources = Array.isArray(summary.sources) ? summary.sources.filter(source => source && readingText(source.title) && readingText(source.url)) : [];

  const overview = el('section', 'results-overview reader-overview');
  const mark = el('div', 'overview-icon'); mark.append(icon('document'));
  const content = el('div', 'reader-overview-copy');
  content.append(el('div', 'section-kicker', 'YOUR REPORT READING'), el('h2', '', readingText(narrative.headline) || 'Your report, in clearer words.'), el('p', 'reader-narrative', readingText(narrative.text) || 'Based on the details you checked and the reference ranges in this report.'));
  const focusCodes = readingCodes(narrative.focus_codes);
  const missingCodes = readingCodes(narrative.missing_codes);
  if (focusCodes.length || missingCodes.length) {
    const details = el('div', 'reader-focus');
    if (focusCodes.length) {
      const focus = el('p'); focus.append(el('strong', '', 'Outside the report range: '), document.createTextNode(focusCodes.join(', '))); details.append(focus);
    }
    if (missingCodes.length) {
      const missing = el('p'); missing.append(el('strong', '', 'More details needed: '), document.createTextNode(missingCodes.join(', '))); details.append(missing);
    }
    content.append(details);
  }
  const edit = el('button', 'text-button', 'Review details ↗'); edit.type = 'button'; edit.dataset.editReview = 'true'; edit.addEventListener('click', () => { state.editingReview = true; state.activeSignature = ''; renderActive(true); });
  overview.append(mark, content, edit); container.append(overview);

  const chips = el('div', 'results-counts');
  const within = Number(counts.within_range || 0); const outside = Number(counts.above_range || 0) + Number(counts.below_range || 0); const missing = Number(counts.needs_review || 0);
  [[within, 'within report range', ''], [outside, 'outside report range', 'outside'], [missing, 'need more detail', 'unresolved']].forEach(([number, label, style]) => { const chip = el('span', `count-chip ${style}`); chip.append(el('b', '', number), document.createTextNode(label)); chips.append(chip); }); container.append(chips);

  // Questions stay near the narrative, ahead of the six detailed metric cards.
  if (questions.length) {
    const section = el('section', 'card care-team-panel');
    section.append(el('div', 'section-kicker', 'TAKE THE CONVERSATION FURTHER'), el('h2', '', 'Questions for your care team'), el('p', 'section-description', 'A starting point for a conversation about the details in this report.'));
    const list = el('ol', 'care-questions');
    questions.forEach(question => {
      const item = el('li', 'care-question');
      item.append(el('h3', '', question.text));
      if (readingText(question.reason)) item.append(el('p', '', question.reason));
      if (readingCodes(question.codes).length) item.append(codeTags(question.codes));
      list.append(item);
    });
    section.append(list); container.append(section);
  }

  if (groups.length) {
    const section = el('section', 'reader-section');
    const heading = el('div', 'section-heading'); heading.append(el('h2', '', 'How these measures fit together')); section.append(heading);
    const grid = el('div', 'reading-groups');
    groups.forEach(group => {
      const card = el('article', 'card reading-group');
      if (readingCodes(group.codes).length) card.append(codeTags(group.codes));
      card.append(el('h3', '', group.title), el('p', 'reading-group-explanation', group.explanation));
      if (readingText(group.limitation)) {
        const context = el('div', 'reading-group-context'); context.append(el('span', 'reading-detail-label', 'Reading context'), el('p', '', group.limitation)); card.append(context);
      }
      if (readingText(group.source_url)) card.append(sourceLink(group.source_url));
      grid.append(card);
    });
    section.append(grid); container.append(section);
  }

  const measurements = el('section', 'reader-section');
  const measurementsHeading = el('div', 'section-heading');
  const headingCopy = el('div'); headingCopy.append(el('h2', '', 'Your checked measurements'), el('p', '', 'The individual readings you confirmed against the original photo.')); measurementsHeading.append(headingCopy); measurements.append(measurementsHeading);
  const cards = el('div', 'metric-cards');
  METRICS.forEach(metric => {
    const item = items.find(result => result.code === metric.code) || { ...metric, value: null, status: 'needs_review', explanation: metric.explanation, comparison: 'A confirmed value, compatible unit, and reference range are needed for a comparison.' };
    const status = Object.hasOwn(STATUS_LABELS, item.status) ? item.status : 'needs_review'; const outsideRange = status === 'above_range' || status === 'below_range';
    const card = el('article', `card metric-card reader-metric-card${outsideRange ? ' outside' : ''}`);
    const heading = el('div', 'metric-card-header'); const label = el('div', 'metric-title');
    label.append(el('span', 'metric-code', metric.code), el('h3', '', readingText(item.name) || metric.name)); heading.append(label, pill(STATUS_LABELS[status], status)); card.append(heading);
    const value = el('div', 'metric-value'); value.append(el('strong', '', item.value === null || item.value === undefined || item.value === '' ? '—' : item.value), el('span', '', item.unit || '')); card.append(value, el('p', 'reference-line', rangeText(item)));
    if (status !== 'needs_review') {
      const low = Number(item.reference_low); const high = Number(item.reference_high); const number = Number(item.value);
      if (Number.isFinite(low) && Number.isFinite(high) && Number.isFinite(number) && high > low) {
        const track = el('div', `range-visual${outsideRange ? ' outside' : ''}`); track.setAttribute('aria-hidden', 'true'); const marker = el('span', 'range-marker'); const position = 20 + (number - low) / (high - low) * 60; marker.style.left = `${Math.max(2, Math.min(97, position))}%`; track.append(marker); card.append(track);
      }
    }
    card.append(el('p', 'metric-comparison', readingText(item.comparison) || 'Compare this result with your care team in the context of your health.'));
    const explanation = el('div', 'metric-explanation'); explanation.append(el('span', 'reading-detail-label', 'What this measures'), el('p', '', readingText(item.explanation) || metric.explanation)); card.append(explanation);
    if (readingText(item.reading_note)) {
      const reading = el('div', 'metric-reading-note'); reading.append(el('span', 'reading-detail-label', 'For this reading'), el('p', '', item.reading_note)); card.append(reading);
    }
    if (readingText(item.limitation)) {
      const context = el('details', 'metric-context'); context.append(el('summary', '', 'What to keep in mind'), el('p', 'metric-limitation', item.limitation)); card.append(context);
    }
    card.append(sourceLink(item.source_url)); cards.append(card);
  });
  measurements.append(cards); container.append(measurements);

  const note = el('div', 'results-note'); note.append(icon('info'), el('p', '', readingText(summary.note) || 'A result outside a reference range does not automatically mean illness, and a result within range does not guarantee good health. Your care team can explain these results alongside your symptoms, history, and other tests. ReportLens does not diagnose or recommend treatment.')); container.append(note);
  if (sources.length) {
    const section = el('section', 'reader-sources'); section.append(el('h2', '', 'Sources behind the explanations'));
    const list = el('ul');
    sources.forEach(source => { const item = el('li'); item.append(sourceLink(source.url, `${source.title} ↗`)); list.append(item); });
    section.append(list); container.append(section);
  }
  const source = el('details', 'card results-source'); source.append(el('summary', '', 'Keep the original in view')); const inner = el('div'); const image = el('img'); image.src = scan.image_url; image.alt = 'Original blood count report'; inner.append(image); if (isDemo(scan)) inner.append(el('p', 'helper', 'Fictional demo report. All information shown is synthetic.')); source.append(inner); container.append(source);
}

function renderActive(force = false) {
  if (!state.activeId) return;
  const scan = state.scans.find(item => item.id === state.activeId); if (!scan) return;
  const signature = JSON.stringify([scan.id, scan.status, scan.error, scan.result, scan.review?.confirmed_at, scan.summary, state.editingReview]);
  if (!force && signature === state.activeSignature) return;
  state.activeSignature = signature;
  $('#intake-view').hidden = true; $('#active-report').hidden = false;
  $('#active-source').textContent = sourceLabel(scan);
  $('#active-heading').textContent = scan.filename || 'Blood count report';
  $('#active-meta').textContent = `${prettyDate(scan.created_at)}${scan.width && scan.height ? ` · ${scan.width} × ${scan.height} pixels` : ''}`;
  const [label, kind] = scanStatus(scan); $('#active-status').textContent = label; $('#active-status').className = `pill ${kind}`;
  const container = $('#report-content'); container.replaceChildren();
  if (scan.status === 'completed') {
    if (scan.review && scan.summary && !state.editingReview) { setStep(2); renderResults(scan, container); }
    else { setStep(1); renderReview(scan, container); }
  } else {
    setStep(0);
    const panel = el('section', 'card processing-card'); const image = el('img'); image.src = scan.image_url; image.alt = 'Report being read'; const copy = el('div');
    if (scan.status === 'failed') {
      copy.append(el('h2', '', 'Let’s try a clearer view.'), el('p', '', scan.error || 'This photo could not be read. Keep the report flat and well lit, then try another photo.'));
      const retry = el('button', 'text-button', 'Add another photo →'); retry.type = 'button'; retry.addEventListener('click', showIntake); copy.append(retry);
    } else {
      copy.append(el('h2', '', scan.status === 'processing' ? 'Reading the small print.' : 'Your report is in the queue.'), el('p', '', 'We’re finding the text and blood count measurements in your photo. You’ll check the details before seeing an explanation.'));
      const progress = el('div', 'progress-track'); progress.setAttribute('role', 'progressbar'); progress.setAttribute('aria-label', 'Reading report'); progress.append(el('span')); copy.append(progress);
      const wait = el('p', 'helper'); wait.append(el('span', 'spinner'), document.createTextNode('This usually takes a few moments. You can return from Report history.')); copy.append(wait);
    }
    panel.append(image, copy); container.append(panel);
  }
  syncControls();
}

function renderGuide() {
  const container = $('#guide-metrics');
  METRICS.forEach(metric => { const card = el('article', 'card guide-card'); card.append(el('div', 'guide-code', metric.code), el('h2', '', metric.name), el('p', '', metric.explanation), sourceLink(CBC_SOURCE)); container.append(card); });
}

async function refresh() {
  if (state.refreshing) return;
  state.refreshing = true;
  try {
    const data = await api('/api/scans');
    state.scans = Array.isArray(data.scans) ? data.scans : [];
    if (!state.serverReachable) setStatus('Connection restored. Your report history is up to date.');
    state.serverReachable = true;
    renderHistory(); renderActive();
  } catch (error) {
    state.serverReachable = false;
    setStatus(`Could not refresh your reports. ${error.message}`, true);
  } finally { state.refreshing = false; }
}

async function deleteScan(id) {
  if (state.busyToken !== null) return;
  if (!window.confirm('Delete this report? Its photo, recognized text, and saved reading will be removed.')) return;
  const token = claimBusy(); if (token === null) return;
  try {
    await api(`/api/scans/${encodeURIComponent(id)}`, { method: 'DELETE' });
    state.scans = state.scans.filter(scan => scan.id !== id); state.draftById.delete(id); renderHistory();
    if (state.activeId === id) showIntake();
    setStatus('Report deleted.');
  } catch (error) { setStatus(error.message, true); if (state.page !== 'new') changePage('new'); }
  finally { releaseBusy(token); }
}

function clearFile() {
  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
  state.previewUrl = null; state.file = null;
  $('#photo').value = ''; $('#phone-photo').value = '';
  $('#selected-preview').removeAttribute('src'); $('#selected-file').hidden = true; $('#empty-file').hidden = false;
  $('.document-art').hidden = false;
  syncControls();
}

function selectFile(file, source = 'upload') {
  if (!file || state.busyToken !== null) return;
  if (!file.type.startsWith('image/') && !/\.(jpe?g|png|webp|heic|heif)$/i.test(file.name || '')) { setStatus('Please choose a JPEG, PNG, or WebP photo of your report.', true); return; }
  if (file.size > 30 * 1024 * 1024) { setStatus('This photo is too large to prepare. Please choose an image smaller than 30 MB.', true); return; }
  clearFile(); state.file = file; state.fileSource = source;
  state.previewUrl = URL.createObjectURL(file); $('#selected-preview').src = state.previewUrl;
  $('#selected-name').textContent = file.name || 'Camera photo'; $('#selected-size').textContent = `${(file.size / 1024 / 1024).toFixed(1)} MB · Ready to read`;
  $('#selected-file').hidden = false; $('#empty-file').hidden = true; $('.document-art').hidden = true;
  setStatus('Photo selected. Choose “Read this report” when you’re ready.'); syncControls();
}

async function preparePhoto(file) {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image(); image.src = url;
    try { await image.decode(); } catch (_error) { throw new Error('This photo format could not be read by your browser. Please choose a JPEG, PNG, or WebP image.'); }
    const scale = Math.min(1, 2200 / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement('canvas'); canvas.width = Math.max(1, Math.round(image.naturalWidth * scale)); canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext('2d'); context.fillStyle = '#ffffff'; context.fillRect(0, 0, canvas.width, canvas.height); context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92));
    if (!blob) throw new Error('The photo could not be prepared. Please try another image.');
    if (blob.size > 5 * 1024 * 1024) throw new Error('This photo is still larger than 5 MB after resizing. Please crop to the report and try again.');
    return blob;
  } finally { URL.revokeObjectURL(url); }
}

$('#upload-form').addEventListener('submit', async event => {
  event.preventDefault(); if (!state.file) return;
  const token = claimBusy(); if (token === null) return;
  releaseCamera(); setStatus('Preparing and uploading your report…');
  try {
    const blob = await preparePhoto(state.file);
    const data = new FormData(); const name = (state.file.name || 'blood-count-report').replace(/\.[^.]+$/, '') + '.jpg'; data.append('photo', blob, name); data.append('source', state.fileSource);
    const scan = scanFromResponse(await api('/api/scans', { method: 'POST', body: data }));
    clearFile(); updateScan(scan); openScan(scan.id);
  } catch (error) { setStatus(error.message, true); }
  finally { releaseBusy(token); }
});

function releaseCamera() {
  state.cameraVersion += 1; state.cameraStarting = false;
  if (state.cameraStream) state.cameraStream.getTracks().forEach(track => track.stop());
  state.cameraStream = null; $('#camera').srcObject = null; $('#camera-panel').hidden = true; syncControls();
}

function prefersNativeCamera(device = navigator) {
  const agent = device.userAgent || '';
  const platform = device.userAgentData?.platform || device.platform || '';
  // Touch support alone does not make a Windows laptop a phone or tablet.
  if (/Windows|Win32|Win64/i.test(platform) || /Windows NT/i.test(agent)) return false;
  if (device.userAgentData?.mobile === true || /Android|iPhone|iPad|iPod/i.test(agent) || /Android|iOS/i.test(platform)) return true;
  // iPadOS Safari can request desktop pages and identify itself as a Mac.
  return (/Mac/i.test(platform) || /Macintosh/i.test(agent)) && device.maxTouchPoints > 1;
}

function cameraErrorMessage(error) {
  let message = error.message || 'The camera could not be opened.';
  if (['NotAllowedError', 'PermissionDeniedError'].includes(error.name)) {
    message = 'Camera permission was denied. Allow camera access for this site in your browser, then try again.';
  } else if (['NotFoundError', 'DevicesNotFoundError'].includes(error.name)) {
    message = 'No camera was found. Connect a camera and try again.';
  } else if (['NotReadableError', 'TrackStartError'].includes(error.name)) {
    message = 'The camera could not be opened. Close other apps using it, then try again.';
  }
  const alternative = prefersNativeCamera()
    ? 'Use “Take a photo” to open your device camera, or “Choose a photo” to upload.'
    : 'Use “Choose a photo” if you want to upload an existing image.';
  return `Live preview unavailable: ${message.replace(/[.\s]+$/, '')}. ${alternative}`;
}

async function startLiveCamera() {
  if (state.busyToken !== null || state.cameraStarting || state.cameraStream) return;
  const version = ++state.cameraVersion; state.cameraStarting = true;
  $('#camera').hidden = true;
  $('#camera-panel').hidden = false;
  syncControls();
  setStatus('Opening your camera. Allow camera access if your browser asks.');
  try {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) throw new Error('Live camera needs HTTPS or localhost in a supported browser');
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 2200 }, height: { ideal: 1600 } }, audio: false });
    if (version !== state.cameraVersion) { stream.getTracks().forEach(track => track.stop()); return; }
    state.cameraStream = stream; $('#camera').srcObject = stream; $('#camera').hidden = false; await $('#camera').play();
    if (version !== state.cameraVersion) return;
    setStatus('Camera ready. Capture a clear, full-page photo, then choose “Read this report”.');
  } catch (error) {
    if (version !== state.cameraVersion) return;
    releaseCamera(); setStatus(cameraErrorMessage(error), true);
  } finally { if (version === state.cameraVersion) { state.cameraStarting = false; syncControls(); } }
}

$('#start-camera').addEventListener('click', startLiveCamera);

$('#stop-camera').addEventListener('click', () => { releaseCamera(); setStatus('Camera closed.'); });
$('#capture').addEventListener('click', async () => {
  const video = $('#camera'); if (state.cameraStarting || !state.cameraStream || !video.videoWidth) return;
  const token = claimBusy(); if (token === null) return;
  try {
    const scale = Math.min(1, 2200 / Math.max(video.videoWidth, video.videoHeight)); const canvas = document.createElement('canvas'); canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale); canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92));
    if (!blob) throw new Error('The camera could not capture that frame. Please try again.');
    releaseCamera(); releaseBusy(token); selectFile(new File([blob], 'camera-report.jpg', { type: 'image/jpeg' }), 'camera');
  } catch (error) { setStatus(error.message, true); }
  finally { releaseBusy(token); }
});

$('#choose-photo').addEventListener('click', () => { if (state.busyToken === null) { $('#photo').value = ''; $('#photo').click(); } });
$('#photo').addEventListener('change', event => selectFile(event.target.files[0], 'upload'));
$('#phone-camera').addEventListener('click', () => {
  if (state.busyToken !== null) return;
  if (prefersNativeCamera()) {
    releaseCamera();
    $('#phone-photo').value = '';
    $('#phone-photo').click();
    return;
  }
  return startLiveCamera();
});
$('#phone-photo').addEventListener('change', event => selectFile(event.target.files[0], 'camera'));
$('#remove-file').addEventListener('click', () => { if (state.busyToken === null) { clearFile(); setStatus(''); } });
$('#back-to-upload').addEventListener('click', showIntake);
$('#delete-active').addEventListener('click', () => { if (state.activeId) deleteScan(state.activeId); });
const dropZone = $('#drop-zone');
['dragenter', 'dragover'].forEach(name => dropZone.addEventListener(name, event => { event.preventDefault(); if (state.busyToken === null) dropZone.classList.add('drag-over'); }));
['dragleave', 'drop'].forEach(name => dropZone.addEventListener(name, event => { event.preventDefault(); dropZone.classList.remove('drag-over'); }));
dropZone.addEventListener('drop', event => { if (state.busyToken === null) selectFile(event.dataTransfer.files[0], 'upload'); });
document.querySelectorAll('[data-page]').forEach(link => link.addEventListener('click', event => { event.preventDefault(); const page = link.dataset.page; if (page === 'new') showIntake(); else changePage(page); }));
$('.brand').addEventListener('click', event => { event.preventDefault(); showIntake(); });
document.querySelectorAll('[data-go-new]').forEach(button => button.addEventListener('click', showIntake));
window.addEventListener('hashchange', () => changePage(location.hash.slice(1), false));
window.addEventListener('pagehide', () => { releaseCamera(); if (state.previewUrl) URL.revokeObjectURL(state.previewUrl); });
document.addEventListener('visibilitychange', () => { if (document.hidden) releaseCamera(); else refresh(); });

async function poll() {
  if (!document.hidden) await refresh();
  window.setTimeout(poll, 2500);
}
renderGuide(); renderHistory(); changePage(location.hash.slice(1) || 'new', false);
api('/api/samples').then(data => { state.samples = Array.isArray(data.samples) ? data.samples : []; renderSamples(); }).catch(() => { state.samples = []; renderSamples(); });
poll();
