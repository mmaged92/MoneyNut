// Drop or upload bank statements: MoneyNut picks each file's account, you confirm.
(function () {
  const drop = document.getElementById('mnDrop');
  if (!drop) return;
  const input = document.getElementById('mnFiles');
  const box = document.getElementById('mnConfirm');
  const rowsEl = document.getElementById('mnRows');
  const go = document.getElementById('mnGo');
  const result = document.getElementById('mnResult');
  const url = (p) => (window.moneyNutUrl ? window.moneyNutUrl(p) : p);
  const csrf = () => document.querySelector('#mnUpload [name=csrfmiddlewaretoken]').value;
  let files = [];
  let accounts = [];

  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function setBusy(text) {
    result.hidden = false;
    result.innerHTML = '<div class="text-muted small"><span class="spinner-border spinner-border-sm me-2"></span>' + esc(text) + '</div>';
  }

  async function send(list) {
    const csv = [...list].filter((f) => /\.csv$/i.test(f.name) || f.type === 'text/csv');
    if (!csv.length) {
      result.hidden = false;
      result.innerHTML = '<div class="alert alert-warning mb-0">Only CSV files can be added. Download the statement as CSV from your bank.</div>';
      return;
    }
    const form = new FormData();
    csv.forEach((f) => form.append('files', f));
    setBusy('Reading ' + csv.length + ' file' + (csv.length > 1 ? 's' : '') + '…');
    try {
      const r = await fetch(url('/trans/upload/preview/'), { method: 'POST', headers: { 'X-CSRFToken': csrf() }, body: form });
      if (!r.ok) throw new Error();
      const data = await r.json();
      accounts = data.accounts;
      files = files.concat(data.files.map((f) => ({ ...f, guess: f.account_id })));
      result.hidden = true;
      render();
    } catch (e) {
      result.innerHTML = '<div class="alert alert-danger mb-0">Couldn\'t read the files. Try again.</div>';
    }
  }

  function counts(f, i) {
    const cols = f.columns && f.columns.length && !f.need_mapping && f.account_id
      ? ' <button type="button" class="btn btn-link btn-sm p-0 ms-1" data-showmap="' + i + '">Columns</button>' : '';
    if (f.need_mapping) return '<td colspan="2" class="small" style="color:var(--mn-warn-text)">Pick the columns below</td>';
    if (f.error) return '<td colspan="2" class="text-danger small">' + esc(f.error) + cols + '</td>';
    if (f.new == null) return '<td colspan="2" class="text-muted small">Pick the account</td>';
    return '<td class="text-end fw-semibold">' + f.new + '</td><td class="text-end text-muted">' + f.dup + cols + '</td>';
  }

  // Bank account or credit card: decides whether "Payment - Thank you" is a card payment or income.
  function cardPicker(f, i) {
    if (!f.account_id || !f.card) return '';
    const cur = f.cardPick || f.card;
    return '<select class="form-select form-select-sm mt-1 mn-card-pick" data-card="' + i + '" aria-label="Statement type">' +
      '<option value="Debit"' + (cur === 'Debit' ? ' selected' : '') + '>Bank account statement</option>' +
      '<option value="Credit"' + (cur === 'Credit' ? ' selected' : '') + '>Credit card statement</option></select>' + mixLine(f, i);
  }

  // Credit cards: some banks write purchases as minus, others as plus. Show what was worked out.
  function mixLine(f, i) {
    if (!f.mix || f.error) return '';
    const n = (c, w) => c + ' ' + w + (c === 1 ? '' : 's');
    return '<div class="small text-muted mt-1">' + n(f.mix.bought, 'purchase') + ', ' + n(f.mix.refunds, 'refund') +
      ' <button type="button" class="btn btn-link btn-sm p-0 ms-1" data-swap="' + i + '">Wrong way round? Swap</button></div>' +
      (f.fix ? '<div class="small mt-1" style="color:var(--mn-warn-text)">Will correct ' + f.fix + ' already saved the wrong way round</div>' : '');
  }

  async function recheck(f) {
    const r = await fetch(url('/trans/upload/check/'), {
      method: 'POST',
      headers: { 'X-CSRFToken': csrf(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: f.id, account_id: f.account_id, card: f.cardPick || null, negative: f.signPick ?? null }),
    });
    if (r.ok) Object.assign(f, await r.json());
    render();
  }

  // Column picker: shown when MoneyNut doesn't recognise the file, or when you tap "Columns".
  function mapRow(f, i) {
    if (!(f.need_mapping || f.showMap) || !f.columns || !f.columns.length) return '';
    const d = f.draft || (f.draft = Object.assign({ split: false }, f.mapping || {}));
    const pick = (field, label) => '<label class="mn-map-field"><span>' + label + '</span><select class="form-select form-select-sm" data-map="' + i + '" data-field="' + field + '">' +
      '<option value="">Choose…</option>' + f.columns.map((c) => '<option value="' + esc(c.name) + '"' + (d[field] === c.name ? ' selected' : '') + '>' +
      esc(c.label) + (c.example ? ' · e.g. ' + esc(c.example) : '') + '</option>').join('') + '</select></label>';
    const amounts = d.split ? pick('out', 'Money out') + pick('in', 'Money in') : pick('amount', 'Amount');
    return '<tr class="mn-map-row"><td colspan="4"><div class="mn-map">' +
      '<div class="small fw-semibold mb-1">Which column is which?' + (f.account_id ? '' : ' <span class="text-muted fw-normal">(pick the account first)</span>') + '</div>' +
      '<div class="mn-map-grid">' + pick('date', 'Date') + pick('description', 'Description') + amounts + '</div>' +
      '<div class="form-check form-check-inline small mt-1"><input class="form-check-input" type="checkbox" id="mnSplit' + i + '" data-map="' + i + '" data-field="split"' + (d.split ? ' checked' : '') + '>' +
      '<label class="form-check-label" for="mnSplit' + i + '">Money out and money in are in separate columns</label></div>' +
      (f.map_error ? '<div class="text-danger small mt-1">' + esc(f.map_error) + '</div>' : '') +
      '<div class="mt-2 d-flex gap-2"><button type="button" class="btn btn-success btn-sm" data-savemap="' + i + '"' + (f.account_id ? '' : ' disabled') + '>Use these columns</button>' +
      (f.need_mapping ? '' : '<button type="button" class="btn btn-outline-secondary btn-sm" data-hidemap="' + i + '">Close</button>') + '</div>' +
      '</div></td></tr>';
  }

  function render() {
    box.hidden = files.length === 0;
    rowsEl.innerHTML = files.map((f, i) => {
      const options = ['<option value="">Pick account…</option>']
        .concat(accounts.map((a) => '<option value="' + a.id + '"' + (a.id === f.account_id ? ' selected' : '') + '>' + esc(a.name) + '</option>'))
        .join('');
      const why = f.guess && f.guess === f.account_id && f.why ? '<div class="small text-muted">Matched by ' + esc(f.why) + '</div>' : '';
      const picker = f.id == null ? '' : '<select class="form-select form-select-sm" data-i="' + i + '"' + (f.account_id ? '' : ' style="border-color:var(--mn-warn-text)"') + '>' + options + '</select>' + why + cardPicker(f, i);
      return '<tr><td class="mn-upload-name"><i class="fa-regular fa-file-lines me-1"></i>' + esc(f.name) +
        ' <button type="button" class="btn btn-link btn-sm p-0 ms-1 text-muted" data-remove="' + i + '" aria-label="Remove">✕</button></td>' +
        '<td style="min-width:12rem">' + picker + '</td>' + counts(f, i) + '</tr>' + mapRow(f, i);
    }).join('');
    const ready = files.filter((f) => f.id != null && !f.error && !f.need_mapping && f.account_id);
    const waiting = files.some((f) => f.id != null && (f.need_mapping || (!f.error && !f.account_id)));
    go.disabled = !ready.length || waiting;
    const n = ready.reduce((s, f) => s + (f.new || 0), 0);
    const fix = ready.reduce((s, f) => s + (f.fix || 0), 0);
    go.textContent = waiting ? 'Pick the account and columns for every file' : 'Confirm · ' + (fix && !n ? '' : 'add ' + n + ' transaction' + (n === 1 ? '' : 's')) + (fix ? (n ? ', ' : '') + 'correct ' + fix : '');
  }

  rowsEl.addEventListener('change', async (e) => {
    if (e.target.dataset.map != null) {
      const f = files[e.target.dataset.map];
      f.draft[e.target.dataset.field] = e.target.type === 'checkbox' ? e.target.checked : e.target.value;
      if (e.target.type === 'checkbox') render();
      return;
    }
    if (e.target.dataset.card != null) {
      const f = files[e.target.dataset.card];
      f.cardPick = e.target.value;
      return recheck(f);
    }
    const i = e.target.dataset.i;
    if (i == null) return;
    const f = files[i];
    f.account_id = e.target.value ? Number(e.target.value) : null;
    f.new = f.dup = null;
    f.error = '';
    f.draft = null;
    f.map_error = '';
    f.card = f.cardPick = f.signPick = f.mix = null;
    f.fix = 0;
    render();
    if (!f.account_id) return;
    recheck(f);
  });

  rowsEl.addEventListener('click', async (e) => {
    const ds = e.target.dataset;
    if (ds.remove != null) {
      files.splice(Number(ds.remove), 1);
      render();
    } else if (ds.swap != null) {
      const f = files[ds.swap];
      f.signPick = !f.negative;
      e.target.disabled = true;
      recheck(f);
    } else if (ds.showmap != null) {
      files[ds.showmap].showMap = true;
      render();
    } else if (ds.hidemap != null) {
      Object.assign(files[ds.hidemap], { showMap: false, draft: null, map_error: '' });
      render();
    } else if (ds.savemap != null) {
      const f = files[ds.savemap];
      e.target.disabled = true;
      const r = await fetch(url('/trans/upload/map/'), {
        method: 'POST',
        headers: { 'X-CSRFToken': csrf(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: f.id, account_id: f.account_id, mapping: f.draft, card: f.cardPick || null, negative: f.signPick ?? null }),
      });
      const data = r.ok ? await r.json() : { map_error: 'Something went wrong. Try again.' };
      if (data.map_error) f.map_error = data.map_error;
      else Object.assign(f, data, { showMap: false, draft: null, map_error: '' });
      render();
    }
  });

  document.getElementById('mnCancel').addEventListener('click', () => {
    files = [];
    render();
  });

  go.addEventListener('click', async () => {
    const chosen = files.filter((f) => f.id != null && !f.error && f.account_id);
    go.disabled = true;
    setBusy('Adding transactions…');
    try {
      const r = await fetch(url('/trans/upload/confirm/'), {
        method: 'POST',
        headers: { 'X-CSRFToken': csrf(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ files: chosen.map((f) => ({ id: f.id, account_id: f.account_id, card: f.cardPick || f.card || null, negative: f.signPick ?? null, remember: f.account_id !== f.guess })) }),
      });
      if (!r.ok) throw new Error();
      const data = await r.json();
      const failed = data.results.filter((x) => x.error);
      files = files.filter((f) => failed.some((x) => x.id === f.id)).map((f) => ({ ...f, error: failed.find((x) => x.id === f.id).error }));
      let html = '<div class="alert alert-success mb-0"><i class="fa-solid fa-circle-check me-1"></i> Added <b>' + data.imported + '</b> new transaction' + (data.imported === 1 ? '' : 's');
      if (data.fixed) html += ', corrected <b>' + data.fixed + '</b>';
      if (data.auto) html += ', ' + data.auto + ' categorised automatically. <a href="' + url('/trans/view/') + '?review=1">Review them</a>';
      html += '.</div>';
      result.innerHTML = html;
      render();
    } catch (e) {
      result.innerHTML = '<div class="alert alert-danger mb-0">Something went wrong. Nothing more was saved; try again.</div>';
      render();
    }
  });

  input.addEventListener('change', () => {
    send(input.files);
    input.value = '';
  });

  // Drop anywhere on the page.
  let depth = 0;
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
  document.addEventListener('dragenter', (e) => { if (hasFiles(e)) { depth++; drop.classList.add('is-over'); } });
  document.addEventListener('dragleave', (e) => { if (hasFiles(e) && --depth <= 0) { depth = 0; drop.classList.remove('is-over'); } });
  document.addEventListener('dragover', (e) => { if (hasFiles(e)) e.preventDefault(); });
  document.addEventListener('drop', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0;
    drop.classList.remove('is-over');
    send(e.dataTransfer.files);
  });
})();
