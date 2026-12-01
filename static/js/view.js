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
  if (!ids.length || !confirm(`Delete ${ids.length} transaction${ids.length === 1 ? '' : 's'}? This can't be undone.`)) return;
  await api('/trans/delete/', 'DELETE', { transaction_id: ids });
  rows = rows.filter((r) => !ids.includes(r.transaction_id));
  gridApi.setGridOption('rowData', rows);
  refreshReviewBanner();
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

init();
