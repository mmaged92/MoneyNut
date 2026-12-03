// Transactions page: search, filters, review of automatic categories, bulk edits.

const url = (p) => window.moneyNutUrl(p);

function getCookie(name) {
  for (const c of (document.cookie || '').split(';')) {
    const [k, ...v] = c.trim().split('=');
    if (k === name) return decodeURIComponent(v.join('='));
  }
  return null;
}

async function api(path, method = 'GET', body) {
  const res = await fetch(url(path), {
    method,
    headers: { 'X-CSRFToken': getCookie('moneynut_csrftoken'), 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}

const TYPE_LABELS = {
  income: 'Money in',
  expense: 'Spending',
  'credit card payment': 'Card payment',
  'refund or cashback': 'Refund',
  'transfer-in': 'Transfer in',
  'transfer-out': 'Transfer out',
};
const MONEY_IN = new Set(['income', 'transfer-in', 'refund or cashback']);
const MONEY_OUT = new Set(['expense', 'transfer-out']);
const money = { format: (v) => window.mnMoney(v) };

let gridApi;
let CATEGORIES = [];
let rows = [];
const filters = { from: '', to: '', account: '', reviewOnly: false, alertOnly: false };

// ---------- cell renderers (build DOM nodes, never HTML strings with bank text)
function flagRenderer(params) {
  const d = params.data;
  if (!d || !d.needs_review) return '';
  const icon = document.createElement('button');
  icon.type = 'button';
  icon.className = 'btn btn-link p-0 mn-flag';
  icon.textContent = '⚑';
  const pct = d.confidence != null ? Math.round(d.confidence * 100) + '% sure' : '';
  icon.title = `Categorised automatically (${pct}). ${d.reason || ''}\nClick if the category is right.`;
  icon.setAttribute('aria-label', 'Confirm automatic category');
  icon.addEventListener('click', () => approve([d.transaction_id]));
  return icon;
}

function alertRenderer(params) {
  const d = params.data;
  if (!d || !d.alert) return '';
  const el = document.createElement('button');
  el.type = 'button';
  if (d.alert === 'warn') { el.className = 'btn btn-link p-0 mn-warn'; el.textContent = '⚠'; }
  else { el.className = 'badge bg-info text-dark border-0 mn-new'; el.textContent = 'New'; }
  el.title = `${d.alert_reason}\nClick if this charge is fine.`;
  el.setAttribute('aria-label', `Unusual: ${d.alert_reason}. Mark as fine`);
  el.addEventListener('click', () => clearAlerts([d.transaction_id]));
  return el;
}

async function clearAlerts(ids) {
  if (!ids.length) return;
  await api('/trans/alerts/clear/', 'POST', { ids });
  for (const r of rows) if (ids.includes(r.transaction_id)) r.alert = '';
  gridApi.refreshCells({ force: true });
  gridApi.onFilterChanged();
  refreshReviewBanner();
}

function amountRenderer(params) {
  const d = params.data;
  if (!d) return '';
  const span = document.createElement('span');
  const value = Number(d.Amount) || 0;
  if (MONEY_IN.has(d.IO)) { span.className = 'mn-in'; span.textContent = '+' + money.format(value); }
  else if (MONEY_OUT.has(d.IO)) { span.className = 'mn-out'; span.textContent = '−' + money.format(value); }
  else { span.className = 'mn-neutral'; span.textContent = money.format(value); }
  return span;
}

// ---------- server updates
async function updateField(path, params) {
  const d = params.data;
  try {
    return await api(path, 'PUT', {
      new_value: params.newValue,
      transaction_id: d.transaction_id,
      category_id: d.category_id,
      Account_id: d.Account_id,
    });
  } catch (e) {
    console.error(e);
    params.node.setDataValue(params.colDef.field, params.oldValue); // put it back
    alertBanner('Could not save that change. Please try again.');
  }
}

async function onCategoryChanged(params) {
  const result = await updateField('/trans/category_update/', params);
  if (!result) return;
  const d = params.data;
  d.Category_Main = result.main_cat;
  d.needs_review = false;
  d.source = 'manual';
  params.api.refreshCells({ rowNodes: [params.node], force: true });
  if (result.suggestion) showRememberToast(result.suggestion);
}

async function approve(ids) {
  if (!ids.length) return;
  await api('/trans/review/approve/', 'POST', { ids });
  for (const r of rows) if (ids.includes(r.transaction_id)) { r.needs_review = false; r.source = 'confirmed'; }
  gridApi.refreshCells({ force: true });
  gridApi.onFilterChanged();
  refreshReviewBanner();
}

async function bulkCategory(ids, category) {
  const result = await api('/trans/bulk_category/', 'POST', { ids, category });
  for (const r of rows) {
    if (!ids.includes(r.transaction_id)) continue;
    r.Category = category;
    r.Category_Main = result.main_cat;
    r.needs_review = false;
    r.source = 'manual';
  }
  gridApi.refreshCells({ force: true });
  refreshReviewBanner();
}

async function deleteRows(ids) {
  if (!ids.length) return;
  // Hide them straight away; really delete only if Undo isn't pressed.
  const before = rows;
  rows = rows.filter((r) => !ids.includes(r.transaction_id));
  gridApi.setGridOption('rowData', rows);
  refreshReviewBanner();
  const keep = await window.mnUndo(`Deleted ${ids.length} transaction${ids.length === 1 ? '' : 's'}`);
  if (!keep) {
    rows = before;
    gridApi.setGridOption('rowData', rows);
    refreshReviewBanner();
    return;
  }
  await api('/trans/delete/', 'DELETE', { transaction_id: ids });
}

// ---------- "remember this" prompt after a manual category change
let pendingSuggestion = null;
function showRememberToast(s) {
  pendingSuggestion = s;
  document.getElementById('mnKeyword').value = s.keyword;
  document.getElementById('mnKwCat').textContent = s.category;
  document.getElementById('mnSimilar').textContent = s.similar_count;
  document.getElementById('mnSimilarWrap').style.display = s.similar_count ? '' : 'none';
  document.getElementById('mnToast').style.display = 'block';
}
function hideToast() { document.getElementById('mnToast').style.display = 'none'; pendingSuggestion = null; }

async function rememberKeyword() {
  if (!pendingSuggestion) return;
  const category = pendingSuggestion.category;
  const keyword = document.getElementById('mnKeyword').value.trim();
  const applySimilar = document.getElementById('mnApplySimilar').checked && pendingSuggestion.similar_count > 0;
  const result = await api('/trans/remember/', 'POST', { keyword, category, apply_similar: applySimilar });
  hideToast();
  if (result.applied) await reload();
  alertBanner(`Saved. Transactions containing "${keyword}" will go to ${category} from now on.`, 'success');
}

// ---------- banners
function alertBanner(text, kind = 'danger') {
  const div = document.createElement('div');
  div.className = `alert alert-${kind} alert-dismissible fade show py-2 d-flex justify-content-between align-items-center`;
  div.setAttribute('role', 'status');
  div.textContent = text;
  const close = document.createElement('button');
  close.className = 'btn-close';
  close.setAttribute('data-bs-dismiss', 'alert');
  close.setAttribute('aria-label', 'Close');
  div.appendChild(close);
  document.querySelector('.card-trans').prepend(div);
  setTimeout(() => div.remove(), 8000);
}

function refreshReviewBanner() {
  const n = rows.filter((r) => r.needs_review).length;
  const banner = document.getElementById('mnReviewBanner');
  document.getElementById('mnReviewCount').textContent = n === 1 ? '1 transaction was' : `${n} transactions were`;
  banner.classList.toggle('d-none', n === 0);
  banner.classList.toggle('d-flex', n > 0);
  const warn = rows.filter((r) => r.alert === 'warn').length;
  const ab = document.getElementById('mnAlertBanner');
  document.getElementById('mnAlertCount').textContent = warn === 1 ? '1 unusual charge' : `${warn} unusual charges`;
  ab.classList.toggle('d-none', warn === 0);
  ab.classList.toggle('d-flex', warn > 0);
  renderCards();
}

// ---------- grid
async function reload() {
  rows = await api('/trans/all/');
  gridApi.setGridOption('rowData', rows);
  refreshReviewBanner();
}

async function init() {
  const [categories, accounts] = await Promise.all([api('/trans/keyword/category'), api('/trans/account_get')]);

  CATEGORIES = categories;
  const bulk = document.getElementById('mnBulkCat');
  for (const c of categories) bulk.add(new Option(c, c));
  const acc = document.getElementById('mnAccount');
  for (const a of accounts) acc.add(new Option(a, a));

  const gridOptions = {
    rowData: [],
    getRowId: (p) => String(p.data.transaction_id),
    pagination: true,
    paginationPageSize: 100,
    paginationPageSizeSelector: [50, 100, 250, 1000],
    defaultColDef: { filter: true, sortable: true, resizable: true },
    columnDefs: [
      { headerName: '', field: 'needs_review', width: 50, cellRenderer: flagRenderer, filter: false, sortable: true },
      { headerName: '', field: 'alert', width: 64, cellRenderer: alertRenderer, filter: false, sortable: true,
        tooltipField: 'alert_reason' },
      { field: 'Date', editable: true, sort: 'desc', width: 120 },
      { field: 'Description', editable: true, flex: 2, minWidth: 220, tooltipField: 'Description' },
      { field: 'Amount', editable: true, cellRenderer: amountRenderer, width: 130, type: 'rightAligned',
        comparator: (a, b) => Number(a) - Number(b) },
      { field: 'Category', editable: true, cellEditor: 'agSelectCellEditor', cellEditorParams: { values: categories }, flex: 1, minWidth: 150 },
      { headerName: 'Group', field: 'Category_Main', flex: 1, minWidth: 120 },
      { headerName: 'Account', field: 'Account Name', editable: true, cellEditor: 'agSelectCellEditor',
        cellEditorParams: { values: accounts }, flex: 1, minWidth: 140 },
      { headerName: 'Type', field: 'IO', editable: true, width: 130, cellEditor: 'agSelectCellEditor',
        cellEditorParams: { values: Object.keys(TYPE_LABELS), formatValue: (v) => TYPE_LABELS[v] || v },
        valueFormatter: (p) => TYPE_LABELS[p.value] || p.value },
      { field: 'notes', headerName: 'Notes', editable: true, flex: 1, minWidth: 140 },
    ],
    rowSelection: { mode: 'multiRow' },
    tooltipShowDelay: 300,
    isExternalFilterPresent: () => !!(filters.from || filters.to || filters.account || filters.reviewOnly || filters.alertOnly),
    doesExternalFilterPass: (node) => {
      const d = node.data;
      if (filters.reviewOnly && !d.needs_review) return false;
      if (filters.alertOnly && !d.alert) return false;
      if (filters.account && d['Account Name'] !== filters.account) return false;
      if (filters.from && d.Date < filters.from) return false;
      if (filters.to && d.Date > filters.to) return false;
      return true;
    },
    onSelectionChanged: () => {
      const n = gridApi.getSelectedRows().length;
      document.getElementById('mnSplitOpen').style.display = n === 1 ? '' : 'none';
      document.getElementById('mnSelCount').textContent = n;
      document.getElementById('mnSelection').classList.toggle('show', n > 0);
    },
    onCellValueChanged: (params) => {
      const f = params.colDef.field;
      if (params.newValue === params.oldValue) return;
      if (f === 'Category') return onCategoryChanged(params);
      const paths = {
        Description: '/trans/descriptionupdate/',
        Date: '/trans/date_update/',
        Amount: '/trans/amount_update/',
        IO: '/trans/IO_update/',
        'Account Name': '/trans/account_update/',
        notes: '/trans/notes_update/',
      };
      if (paths[f]) updateField(paths[f], params);
    },
  };

  gridApi = agGrid.createGrid(document.querySelector('#myGridtransview'), gridOptions);
  gridApi.addEventListener('modelUpdated', renderCards);
  fillSheetCategories();
  gridApi.setGridOption('loading', true);
  await reload();
  gridApi.setGridOption('loading', false);

  if (new URLSearchParams(location.search).get('unusual')) {
    document.getElementById('mnAlertOnly').checked = true;
    filters.alertOnly = true;
    gridApi.onFilterChanged();
  }
  if (new URLSearchParams(location.search).get('review')) {
    document.getElementById('mnReviewOnly').checked = true;
    filters.reviewOnly = true;
    gridApi.onFilterChanged();
  }
  const q = new URLSearchParams(location.search).get('q');
  if (q) {
    document.getElementById('mnSearch').value = q;
    gridApi.setGridOption('quickFilterText', q);
  }
  syncChips();
}

// ---------- toolbar wiring
const selectedIds = () => gridApi.getSelectedRows().map((r) => r.transaction_id);

document.getElementById('mnSearch').addEventListener('input', (e) => gridApi.setGridOption('quickFilterText', e.target.value));
for (const [id, key] of [['mnFrom', 'from'], ['mnTo', 'to'], ['mnAccount', 'account']]) {
  document.getElementById(id).addEventListener('change', (e) => { filters[key] = e.target.value; gridApi.onFilterChanged(); });
}
document.getElementById('mnReviewOnly').addEventListener('change', (e) => { filters.reviewOnly = e.target.checked; gridApi.onFilterChanged(); });
document.getElementById('mnShowReview').addEventListener('click', () => {
  document.getElementById('mnReviewOnly').checked = true;
  filters.reviewOnly = true;
  gridApi.onFilterChanged();
});
document.getElementById('mnClear').addEventListener('click', () => {
  Object.assign(filters, { from: '', to: '', account: '', reviewOnly: false, alertOnly: false });
  document.getElementById('mnAlertOnly').checked = false;
  for (const id of ['mnFrom', 'mnTo', 'mnAccount', 'mnSearch']) document.getElementById(id).value = '';
  document.getElementById('mnReviewOnly').checked = false;
  gridApi.setGridOption('quickFilterText', '');
  gridApi.onFilterChanged();
});
document.getElementById('mnApprove').addEventListener('click', () => approve(selectedIds()));
// Every transaction waiting for review, confirmed at once (with a few seconds to undo).
document.getElementById('mnApproveAll').addEventListener('click', async () => {
  const ids = rows.filter((r) => r.needs_review).map((r) => r.transaction_id);
  if (!ids.length) return;
  const go = await window.mnUndo(`Marking ${ids.length} transaction${ids.length === 1 ? '' : 's'} as correct`);
  if (!go) return;
  await approve(ids);
  if (window.mnToast) window.mnToast(`${ids.length} confirmed`);
});
document.getElementById('mnClearAlert').addEventListener('click', () => clearAlerts(selectedIds()));
document.getElementById('mnAlertOnly').addEventListener('change', (e) => { filters.alertOnly = e.target.checked; gridApi.onFilterChanged(); });
document.getElementById('mnShowAlerts').addEventListener('click', () => {
  document.getElementById('mnAlertOnly').checked = true;
  filters.alertOnly = true;
  gridApi.onFilterChanged();
});
document.getElementById('mnScan').addEventListener('click', async (e) => {
  e.target.disabled = true;
  try {
    const result = await api('/trans/alerts/scan/', 'POST');
    await reload();
    alertBanner(result.flagged
      ? `${result.flagged} charge${result.flagged === 1 ? '' : 's'} in the last 30 days look unusual or are first-time merchants.`
      : 'Nothing unusual in the last 30 days.', result.flagged ? 'warning' : 'success');
  } finally { e.target.disabled = false; }
});
document.getElementById('mnBulkApply').addEventListener('click', () => {
  const cat = document.getElementById('mnBulkCat').value;
  if (cat) bulkCategory(selectedIds(), cat);
});
document.getElementById('mnDelete').addEventListener('click', () => deleteRows(selectedIds()));
document.getElementById('mnExport').addEventListener('click', () =>
  gridApi.exportDataAsCsv({ fileName: 'moneynut-transactions.csv', onlySelected: false, allColumns: false }));
document.getElementById('mnAutocat').addEventListener('click', async (e) => {
  e.target.disabled = true;
  try {
    const result = await api('/trans/autocategorize/', 'POST');
    await reload();
    alertBanner(result.count
      ? `Categorised ${result.count} transaction${result.count === 1 ? '' : 's'} automatically. They're flagged for you to check.`
      : 'Nothing new to categorise. Remaining unassigned transactions are ones MoneyNut isn\'t confident about yet.', 'success');
  } finally { e.target.disabled = false; }
});
document.getElementById('mnRemember').addEventListener('click', rememberKeyword);
document.getElementById('mnToastNo').addEventListener('click', hideToast);
document.getElementById('mnToastClose').addEventListener('click', hideToast);

// ---------- split one transaction into parts
let splitting = null;
function splitRow(amount = '', category = '') {
  const row = document.createElement('div');
  row.className = 'd-flex gap-2 mb-1 mn-split-row';
  const amt = document.createElement('input');
  amt.type = 'number'; amt.step = '0.01'; amt.min = '0.01'; amt.className = 'form-control form-control-sm';
  amt.style.width = '130px'; amt.value = amount; amt.setAttribute('aria-label', 'Amount');
  const sel = document.createElement('select');
  sel.className = 'form-select form-select-sm w-auto'; sel.setAttribute('aria-label', 'Category');
  for (const c of CATEGORIES) sel.add(new Option(c, c, false, c === category));
  amt.addEventListener('input', updateSplitLeft);
  row.append(amt, sel);
  document.getElementById('mnSplitRows').appendChild(row);
}
function updateSplitLeft() {
  const used = [...document.querySelectorAll('.mn-split-row input')].reduce((t, i) => t + (Number(i.value) || 0), 0);
  const left = Math.round((Number(splitting.Amount) - used) * 100) / 100;
  const el = document.getElementById('mnSplitLeft');
  el.textContent = money.format(left);
  el.className = left === 0 ? 'text-success' : 'text-danger';
}
document.getElementById('mnSplitOpen').addEventListener('click', () => {
  splitting = gridApi.getSelectedRows()[0];
  document.getElementById('mnSplitDesc').textContent = `${splitting.Description} (${money.format(splitting.Amount)})`;
  document.getElementById('mnSplitRows').replaceChildren();
  splitRow(splitting.Amount, splitting.Category);
  splitRow('', splitting.Category);
  updateSplitLeft();
  document.getElementById('mnSplit').style.display = '';
});
document.getElementById('mnSplitAdd').addEventListener('click', () => { splitRow(); updateSplitLeft(); });
document.getElementById('mnSplitCancel').addEventListener('click', () => { document.getElementById('mnSplit').style.display = 'none'; });
document.getElementById('mnSplitSave').addEventListener('click', async () => {
  const parts = [...document.querySelectorAll('.mn-split-row')].map((r) => ({
    amount: r.querySelector('input').value, category: r.querySelector('select').value,
  })).filter((p) => Number(p.amount) > 0);
  const res = await fetch(url('/trans/split/'), {
    method: 'POST',
    headers: { 'X-CSRFToken': getCookie('moneynut_csrftoken'), 'Content-Type': 'application/json' },
    body: JSON.stringify({ transaction_id: splitting.transaction_id, parts }),
  });
  const body = await res.json();
  if (!res.ok) { alertBanner(body.error || 'Could not split'); return; }
  document.getElementById('mnSplit').style.display = 'none';
  await reload();
  alertBanner(`Split into ${body.ids.length} transactions.`, 'success');
});

// ---------- phone: transactions as cards (swipe right on ⚑ to confirm)
const phone = window.matchMedia('(max-width: 767.98px)');
let cardLimit = 60;
let sheetRow = null;

function cardFor(d) {
  const wrap = document.createElement('div');
  wrap.className = 'mn-txcard-wrap';
  const card = document.createElement('button');
  card.type = 'button';
  card.className = 'mn-txcard' + (d.alert === 'warn' ? ' mn-warn' : '');
  const icon = document.createElement('span');
  icon.className = 'mn-txicon';
  icon.setAttribute('aria-hidden', 'true');
  icon.textContent = (String(d.Description || '?').replace(/[^A-Za-z0-9]/g, '').charAt(0) || '?').toUpperCase();
  const main = document.createElement('span');
  main.className = 'mn-txmain';
  const name = document.createElement('span');
  name.className = 'mn-txname';
  name.textContent = d.Description;
  const sub = document.createElement('span');
  sub.className = 'mn-txsub';
  sub.append(document.createTextNode(`${d.Category}${d['Account Name'] ? ' · ' + d['Account Name'] : ''}`));
  if (d.needs_review) {
    const tag = document.createElement('span');
    tag.className = 'mn-tag-review';
    tag.textContent = ` · ⚑ ${d.confidence != null ? Math.round(d.confidence * 100) + '% sure' : 'check'}`;
    sub.append(tag);
  }
  if (d.alert) {
    const tag = document.createElement('span');
    tag.className = 'mn-tag-warn';
    tag.textContent = d.alert === 'warn' ? ` · ⚠ ${d.alert_reason || 'unusual'}` : ' · New merchant';
    sub.append(tag);
  }
  main.append(name, sub);
  const amt = document.createElement('span');
  amt.className = 'mn-txamt' + (MONEY_IN.has(d.IO) ? ' in' : '');
  const value = Number(d.Amount) || 0;
  amt.textContent = (MONEY_IN.has(d.IO) ? '+' : MONEY_OUT.has(d.IO) ? '−' : '') + money.format(value);
  card.append(icon, main, amt);
  card.setAttribute('aria-label', `${d.Description}, ${amt.textContent}, ${d.Category}. Open to edit`);
  card.addEventListener('click', () => { if (!card.dataset.swiped) openSheet(d); });

  if (d.needs_review) {
    const hint = document.createElement('span');
    hint.className = 'mn-swipe-hint';
    hint.setAttribute('aria-hidden', 'true');
    hint.textContent = '✓ Correct';
    wrap.append(hint);
    let x0 = null; let y0 = 0; let dx = 0;
    card.addEventListener('pointerdown', (e) => { x0 = e.clientX; y0 = e.clientY; dx = 0; card.style.transition = 'none'; });
    card.addEventListener('pointermove', (e) => {
      if (x0 === null) return;
      dx = e.clientX - x0;
      if (Math.abs(e.clientY - y0) > Math.abs(dx)) { x0 = null; card.style.transform = ''; return; }
      if (dx > 0) { wrap.classList.add('mn-swiping'); card.style.transform = `translateX(${Math.min(dx, 140)}px)`; }
    });
    const end = () => {
      if (x0 === null) return;
      card.style.transition = '';
      x0 = null;
      if (dx > 90) {
        card.dataset.swiped = '1';
        card.style.transform = 'translateX(100%)';
        setTimeout(() => approve([d.transaction_id]), 180);
      } else {
        card.style.transform = '';
        setTimeout(() => wrap.classList.remove('mn-swiping'), 200);
        if (dx > 8) { card.dataset.swiped = '1'; setTimeout(() => { delete card.dataset.swiped; }, 50); }
      }
    };
    card.addEventListener('pointerup', end);
    card.addEventListener('pointercancel', end);
  }
  wrap.append(card);
  return wrap;
}

function renderCards() {
  const box = document.getElementById('mnCards');
  if (!box || !gridApi || !phone.matches) return;
  const list = [];
  gridApi.forEachNodeAfterFilterAndSort((n) => { if (n.data) list.push(n.data); });
  box.replaceChildren();
  if (!list.length) {
    const empty = document.createElement('div');
    empty.className = 'mn-empty';
    empty.innerHTML = '<div class="mn-empty-icon" aria-hidden="true"><i class="fa-solid fa-receipt"></i></div><h3>No transactions to show</h3><p></p>';
    empty.querySelector('p').textContent = rows.length ? 'Nothing matches these filters.' : 'Upload a bank statement (CSV) to get started.';
    if (!rows.length) {
      const a = document.createElement('a');
      a.className = 'btn btn-primary';
      a.href = url('/trans/');
      a.textContent = 'Upload a CSV';
      empty.append(a);
    }
    box.append(empty);
    return;
  }
  let day = '';
  for (const d of list.slice(0, cardLimit)) {
    const ds = String(d.Date).slice(0, 10);
    if (ds !== day) {
      day = ds;
      const h = document.createElement('p');
      h.className = 'mn-txday';
      const dt = new Date(ds + 'T12:00:00');
      h.textContent = Number.isNaN(dt.getTime()) ? ds : dt.toLocaleDateString('en-CA', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
      box.append(h);
    }
    box.append(cardFor(d));
  }
  if (list.length > cardLimit) {
    const more = document.createElement('button');
    more.type = 'button';
    more.className = 'btn btn-outline-secondary mn-txmore';
    more.textContent = `Show more (${list.length - cardLimit} left)`;
    more.addEventListener('click', () => { cardLimit += 60; renderCards(); });
    box.append(more);
  }
}
(phone.addEventListener ? phone.addEventListener.bind(phone, 'change') : phone.addListener.bind(phone))(renderCards);

// Filter chips (phone): All / To review / Unusual
function syncChips() {
  const state = filters.reviewOnly ? 'review' : filters.alertOnly ? 'unusual' : 'all';
  document.querySelectorAll('[data-mn-filter]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mnFilter === state)));
}
document.querySelectorAll('[data-mn-filter]').forEach((b) => b.addEventListener('click', () => {
  filters.reviewOnly = b.dataset.mnFilter === 'review';
  filters.alertOnly = b.dataset.mnFilter === 'unusual';
  document.getElementById('mnReviewOnly').checked = filters.reviewOnly;
  document.getElementById('mnAlertOnly').checked = filters.alertOnly;
  cardLimit = 60;
  gridApi.onFilterChanged();
  syncChips();
}));
for (const id of ['mnReviewOnly', 'mnAlertOnly', 'mnClear', 'mnShowReview', 'mnShowAlerts']) {
  document.getElementById(id).addEventListener(id.startsWith('mnShow') || id === 'mnClear' ? 'click' : 'change', () => setTimeout(syncChips));
}

// Edit sheet for one transaction (phone)
function fillSheetCategories() {
  const sel = document.getElementById('mnTxCat');
  sel.replaceChildren();
  for (const c of CATEGORIES) sel.add(new Option(c, c));
}
function sheet() { return bootstrap.Modal.getOrCreateInstance(document.getElementById('mnTxSheet')); }
function openSheet(d) {
  sheetRow = d;
  document.getElementById('mnTxSheetTitle').textContent = d.Description;
  const sign = MONEY_IN.has(d.IO) ? '+' : MONEY_OUT.has(d.IO) ? '−' : '';
  document.getElementById('mnTxSheetSub').textContent = `${String(d.Date).slice(0, 10)} · ${sign}${money.format(Number(d.Amount) || 0)}${d['Account Name'] ? ' · ' + d['Account Name'] : ''}`;
  const note = [];
  if (d.needs_review) note.push(`⚑ Categorised automatically${d.reason ? ': ' + d.reason : ''}.`);
  if (d.alert) note.push(`⚠ ${d.alert_reason || 'Unusual charge'}.`);
  const noteEl = document.getElementById('mnTxSheetNote');
  noteEl.textContent = note.join(' ');
  noteEl.style.display = note.length ? '' : 'none';
  document.getElementById('mnTxCat').value = d.Category;
  document.getElementById('mnTxNotes').value = d.notes || '';
  document.getElementById('mnTxApprove').style.display = d.needs_review ? '' : 'none';
  document.getElementById('mnTxFine').style.display = d.alert ? '' : 'none';
  sheet().show();
}
document.getElementById('mnTxApprove').addEventListener('click', async () => { sheet().hide(); await approve([sheetRow.transaction_id]); });
document.getElementById('mnTxFine').addEventListener('click', async () => { sheet().hide(); await clearAlerts([sheetRow.transaction_id]); });
document.getElementById('mnTxDelete').addEventListener('click', () => { sheet().hide(); deleteRows([sheetRow.transaction_id]); });
document.getElementById('mnTxSave').addEventListener('click', async () => {
  const d = sheetRow;
  const newCat = document.getElementById('mnTxCat').value;
  const newNotes = document.getElementById('mnTxNotes').value;
  sheet().hide();
  try {
    if (newCat !== d.Category) {
      const result = await api('/trans/category_update/', 'PUT', {
        new_value: newCat, transaction_id: d.transaction_id, category_id: d.category_id, Account_id: d.Account_id,
      });
      d.Category = newCat;
      d.Category_Main = result.main_cat;
      d.needs_review = false;
      d.source = 'manual';
      if (result.suggestion) showRememberToast(result.suggestion);
    }
    if (newNotes !== (d.notes || '')) {
      await api('/trans/notes_update/', 'PUT', { new_value: newNotes, transaction_id: d.transaction_id });
      d.notes = newNotes;
    }
    gridApi.refreshCells({ force: true });
    refreshReviewBanner();
    if (window.mnToast) window.mnToast('Saved');
  } catch (e) {
    alertBanner('Could not save that change. Please try again.');
  }
});

init();
