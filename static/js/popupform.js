// "Bank file columns" pop-up on the upload page: set an account's CSV columns by hand.
const fm = (id) => document.getElementById(id);
const FM_SPLIT = '||';

function togglePopup() {
  const overlay = fm('popupOverlay');
  overlay.classList.toggle('show');
  if (overlay.classList.contains('show')) {
    fmMessage('');
    fm('account_name_mapping').focus();
  }
}

function fmMessage(text, ok) {
  const el = fm('fmMsg');
  el.textContent = text;
  el.className = 'small ' + (ok ? 'text-success' : 'text-danger');
}

function fmShowSplit() {
  const split = fm('fmSplit').checked;
  fm('fmOne').hidden = split;
  fm('fmTwo').hidden = !split;
}

function fmFill(m) {
  m = m || {};
  fm('Date_column_name').value = m.date || '';
  fm('Description_column_name').value = m.description || '';
  fm('fmSplit').checked = !!m.split;
  fm('Amount_column_name').value = m.amount || '';
  fm('fmOut').value = m.out || '';
  fm('fmIn').value = m.in || '';
  fmShowSplit();
}

fm('fmSplit').addEventListener('change', fmShowSplit);

// Show what is saved for the account you pick.
fm('account_name_mapping').addEventListener('change', async (e) => {
  fmMessage('');
  fm('fmSaved').textContent = '';
  if (!e.target.value) return fmFill(null);
  try {
    const r = await fetch(window.moneyNutUrl('/trans/file_mapping/?account=' + encodeURIComponent(e.target.value)));
    const data = await r.json();
    fmFill(data.mapping);
    fm('fmSaved').textContent = data.mapping
      ? 'These are the columns saved for this account. Change them if they are wrong.'
      : 'No columns saved yet. MoneyNut will try to recognise them on its own.';
  } catch (err) {
    fmFill(null);
  }
});

fm('save_btn').addEventListener('click', async () => {
  const account = fm('account_name_mapping').value;
  const date = fm('Date_column_name').value.trim();
  const description = fm('Description_column_name').value.trim();
  const split = fm('fmSplit').checked;
  const amount = split
    ? fm('fmOut').value.trim() && fm('fmIn').value.trim() && fm('fmOut').value.trim() + FM_SPLIT + fm('fmIn').value.trim()
    : fm('Amount_column_name').value.trim();
  if (!account) return fmMessage('Choose an account.');
  if (!date || !description || !amount) return fmMessage('Fill in every column name.');

  const response = await fetch(window.moneyNutUrl('/trans/file_mapping/'), {
    method: 'POST',
    headers: { 'X-CSRFToken': getCookie('moneynut_csrftoken'), 'Content-Type': 'application/json' },
    body: JSON.stringify({
      Date_column_name: date,
      Description_column_name: description,
      Amount_column_name: amount,
      account_name_mapping: account,
    }),
  });
  if (!response.ok) return fmMessage("Couldn't save. Try again.");
  fmMessage('Saved.', true);
  setTimeout(togglePopup, 700);
});

// Close with Escape or a click outside the box.
fm('popupOverlay').addEventListener('click', (e) => { if (e.target.id === 'popupOverlay') togglePopup(); });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && fm('popupOverlay').classList.contains('show')) togglePopup();
});

function getCookie(name) {
  const match = document.cookie.split(';').map((c) => c.trim()).find((c) => c.startsWith(name + '='));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}
