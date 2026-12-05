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

  function counts(f) {
    if (f.error) return '<td colspan="2" class="text-danger small">' + esc(f.error) + '</td>';
    if (f.new == null) return '<td colspan="2" class="text-muted small">Pick the account</td>';
    return '<td class="text-end fw-semibold">' + f.new + '</td><td class="text-end text-muted">' + f.dup + '</td>';
  }

  function render() {
    box.hidden = files.length === 0;
    rowsEl.innerHTML = files.map((f, i) => {
      const options = ['<option value="">Pick account…</option>']
        .concat(accounts.map((a) => '<option value="' + a.id + '"' + (a.id === f.account_id ? ' selected' : '') + '>' + esc(a.name) + '</option>'))
        .join('');
      const why = f.guess && f.guess === f.account_id && f.why ? '<div class="small text-muted">Matched by ' + esc(f.why) + '</div>' : '';
      const picker = f.id == null ? '' : '<select class="form-select form-select-sm" data-i="' + i + '"' + (f.account_id ? '' : ' style="border-color:var(--mn-warn-text)"') + '>' + options + '</select>' + why;
      return '<tr><td class="mn-upload-name"><i class="fa-regular fa-file-lines me-1"></i>' + esc(f.name) +
        ' <button type="button" class="btn btn-link btn-sm p-0 ms-1 text-muted" data-remove="' + i + '" aria-label="Remove">✕</button></td>' +
        '<td style="min-width:12rem">' + picker + '</td>' + counts(f) + '</tr>';
    }).join('');
    const ready = files.filter((f) => f.id != null && !f.error && f.account_id);
    const waiting = files.some((f) => f.id != null && !f.error && !f.account_id);
    go.disabled = !ready.length || waiting;
    const n = ready.reduce((s, f) => s + (f.new || 0), 0);
    go.textContent = waiting ? 'Pick an account for every file' : 'Confirm · add ' + n + ' transaction' + (n === 1 ? '' : 's');
  }

  rowsEl.addEventListener('change', async (e) => {
    const i = e.target.dataset.i;
    if (i == null) return;
    const f = files[i];
    f.account_id = e.target.value ? Number(e.target.value) : null;
    f.new = f.dup = null;
    f.error = '';
    render();
    if (!f.account_id) return;
    const r = await fetch(url('/trans/upload/check/'), {
      method: 'POST',
      headers: { 'X-CSRFToken': csrf(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: f.id, account_id: f.account_id }),
    });
    if (r.ok) Object.assign(f, await r.json());
    render();
  });

  rowsEl.addEventListener('click', (e) => {
    const i = e.target.dataset.remove;
    if (i == null) return;
    files.splice(Number(i), 1);
    render();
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
        body: JSON.stringify({ files: chosen.map((f) => ({ id: f.id, account_id: f.account_id, remember: f.account_id !== f.guess })) }),
      });
      if (!r.ok) throw new Error();
      const data = await r.json();
      const failed = data.results.filter((x) => x.error);
      files = files.filter((f) => failed.some((x) => x.id === f.id)).map((f) => ({ ...f, error: failed.find((x) => x.id === f.id).error }));
      let html = '<div class="alert alert-success mb-0"><i class="fa-solid fa-circle-check me-1"></i> Added <b>' + data.imported + '</b> new transaction' + (data.imported === 1 ? '' : 's');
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
