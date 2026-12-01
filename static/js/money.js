// Shared money formatting and the "transactions behind this slice" pop-up.
// Loaded on every page from layout.html, right after the grid library.

// 2524.5 -> "2,524.50$", -12 -> "−12.00$"
window.mnMoney = function (value) {
  const n = Number(value);
  if (value === null || value === undefined || value === '' || Number.isNaN(n)) return value ?? '';
  const text = Math.abs(n).toLocaleString('en-CA', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return (n < 0 ? '−' : '') + text + '$';
};

// Every table (ag-grid) on the site: show money columns as currency.
// Matches columns by name, so new tables get it automatically; edited values stay plain numbers.
(function patchGrids() {
  if (!window.agGrid || !agGrid.createGrid) return;
  const MONEY = /amount|spent|target|remain|remian|balance|income|saving|goal|total|budget|^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)$/i;
  const NOT_MONEY = /_id$|^id$|date|created|_on$|frequency|status|category|name|number|type|year|month$|io$/i;
  const lib = window.agGrid;
  const original = lib.createGrid.bind(lib);
  const createGrid = function (el, options, ...rest) {
    for (const col of options.columnDefs || []) {
      const key = col.field || '';
      if (!MONEY.test(key) || NOT_MONEY.test(key) || col.valueFormatter || col.cellRenderer) continue;
      col.valueFormatter = (p) => (typeof p.value === 'number' || (typeof p.value === 'string' && p.value !== '' && !Number.isNaN(Number(p.value))))
        ? window.mnMoney(p.value) : p.value;
      col.type = col.type || 'rightAligned';
    }
    return original(el, options, ...rest);
  };
  // The library's own createGrid can't be replaced, so pages get a thin wrapper around the library instead.
  window.agGrid = new Proxy(lib, { get: (target, key) => (key === 'createGrid' ? createGrid : target[key]) });
})();

// Pop-up table of the transactions behind a chart slice.
// point: {label, kind: 'group'|'category', id}; period: '' (this month) or 'selected' (monthly report's month).
window.mnShowSlice = async function (point, period = '') {
  let modal = document.getElementById('mnSliceModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.className = 'modal fade';
    modal.id = 'mnSliceModal';
    modal.tabIndex = -1;
    modal.setAttribute('aria-labelledby', 'mnSliceTitle');
    modal.setAttribute('aria-hidden', 'true');
    modal.innerHTML = `
      <div class="modal-dialog modal-lg modal-dialog-scrollable"><div class="modal-content">
        <div class="modal-header"><h2 class="modal-title h5" id="mnSliceTitle"></h2>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button></div>
        <div class="modal-body"><table class="table table-sm table-hover mb-0">
          <thead><tr><th>Date</th><th>Description</th><th class="mn-slice-cat">Category</th><th class="text-end">Amount</th></tr></thead>
          <tbody id="mnSliceRows"></tbody></table></div>
        <div class="modal-footer justify-content-between"><strong id="mnSliceTotal"></strong>
          <a class="btn btn-sm btn-outline-primary" href="${window.moneyNutUrl('/trans/view/')}">Open all transactions</a></div>
      </div></div>`;
    document.body.appendChild(modal);
  }
  const q = `kind=${encodeURIComponent(point.kind)}&id=${encodeURIComponent(point.id)}${period ? '&period=' + period : ''}`;
  const res = await fetch(window.moneyNutUrl(`/expense/dashboard/slice_transactions/?${q}`));
  const data = await res.json();
  const showCat = point.kind === 'group';
  document.getElementById('mnSliceTitle').textContent = `${point.label}: ${data.month || 'this month'}`;
  modal.querySelector('.mn-slice-cat').style.display = showCat ? '' : 'none';
  const body = document.getElementById('mnSliceRows');
  body.replaceChildren();
  for (const r of data.rows) {
    const tr = document.createElement('tr');
    const cells = [r.date, (r.needs_review ? '⚑ ' : '') + r.description, showCat ? r.category : null, window.mnMoney(r.amount)];
    cells.forEach((text, i) => {
      if (text === null) return;
      const td = document.createElement('td');
      td.textContent = text;
      if (i === 3) td.className = 'text-end';
      tr.appendChild(td);
    });
    body.appendChild(tr);
  }
  if (!data.rows.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 4; td.className = 'text-muted'; td.textContent = 'No transactions.';
    tr.appendChild(td); body.appendChild(tr);
  }
  document.getElementById('mnSliceTotal').textContent =
    `${data.rows.length} transaction${data.rows.length === 1 ? '' : 's'}, total ${window.mnMoney(data.total)}`;
  bootstrap.Modal.getOrCreateInstance(modal).show();
};
