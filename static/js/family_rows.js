// Sharing budget, income and saving rows with Family. Sharing never moves a row:
// it stays in its owner's Personal view and also shows in Family.
(function () {
  const bar = document.getElementById('mnFamilyRows');

  // Extra table column, only when there is a joint account.
  window.mnFamilyColumn = function () {
    if (!bar) return [];
    if (bar.dataset.view === 'family') return [{ field: 'owner', headerName: 'Whose', filter: true }];
    return [{
      colId: 'shared',
      headerName: 'Family',
      filter: true,
      valueGetter: (p) => (p.data.shared ? 'Shared' : 'Only me'),
    }];
  };
  if (!bar) return;

  bar.addEventListener('click', async (e) => {
    const button = e.target.closest('button[data-share]');
    if (!button) return;
    const share = button.dataset.share === '1';
    const ids = gridApi.getSelectedRows().map((row) => row[bar.dataset.idField]);
    if (!ids.length) { window.mnToast?.('Tick some rows first'); return; }
    button.disabled = true;
    const res = await fetch(bar.dataset.url, {
      method: 'POST',
      headers: { 'X-CSRFToken': getCookie('moneynut_csrftoken'), 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids, family: share }),
    });
    const data = await res.json().catch(() => ({}));
    const rows = `${data.changed} row${data.changed === 1 ? '' : 's'}`;
    window.mnToast?.(!res.ok ? (data.error || 'Could not save that')
      : share ? `${rows} now in Family too` : `${rows} no longer in Family`);
    button.disabled = false;
    if (res.ok) setTimeout(() => window.location.reload(), 900);
  });
})();
