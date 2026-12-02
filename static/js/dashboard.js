async function fetchTotalSpent() {
  const response = await fetch(
    window.moneyNutUrl('/expense/dashboard/total_spent'),
  );
  const Data = await response.json();
  document.getElementById('total-spent').innerText = Data;
  return Data;
}

async function fetchTotalBalance() {
  const response = await fetch(
    window.moneyNutUrl('/expense/dashboard/current_balance'),
  );
  const Data = await response.json();
  document.getElementById('current-balance').innerText = Data;
  return Data;
}

async function fetchTotalremaining() {
  const response = await fetch(
    window.moneyNutUrl('/expense/dashboard/fixed_fees_remaining'),
  );
  const Data = await response.json();
  document.getElementById('fixed-fees-remaining').innerText = Data;
  return Data;
}

async function fetchStatus() {
  const response = await fetch(
    window.moneyNutUrl('/expense/dashboard/this_month_status'),
  );
  const Data = await response.json();
  document.getElementById('budget-status').innerText = Data;
  return Data;
}

async function fetchSpent() {
  const response = await fetch(
    window.moneyNutUrl('/expense/dashboard/spent_trend'),
  );
  const Data = await response.json();
  return Data;
}
async function fetchSpentPercentage() {
  const response = await fetch(
    window.moneyNutUrl('/expense/dashboard/this_month_spent_percentage'),
  );
  const Data = await response.json();
  return Data;
}

async function fetchTransData() {
  const response = await fetch(
    window.moneyNutUrl('/expense/dashboard/this_month_trans'),
  );
  const Data = await response.json();
  return Data;
}

async function fetchsubcatData() {
  const response = await fetch(
    window.moneyNutUrl(
      '/expense/dashboard/this_month_spent_sub_categ_percentage',
    ),
  );
  const Data = await response.json();
  return Data;
}
async function fetchsubcatDataInverse() {
  const response = await fetch(
    window.moneyNutUrl(
      '/expense/dashboard/this_month_spent_sub_categ_percentage_inverse',
    ),
  );
  const Data = await response.json();
  return Data;
}

async function initGrid() {
  fetchTotalSpent();
  fetchTotalBalance();
  fetchTotalremaining();
  fetchStatus();

  const Spent_data = await fetchSpent();
  const Spent_Pie = await fetchBreakdown('group');

  const Subcat_spent = await fetchsubcatData();
  const Subcat_spent_inverse = await fetchsubcatDataInverse();

  var chart = new MNChart('chartContainer', {
    animationEnabled: true,
    responsive: true,
    theme: 'light2',
    title: {
      text: 'Total Spent',
    },
    axisX: {
      valueFormatString: 'DD MMM',
      crosshair: {
        enabled: true,
        snapToDataPoint: true,
      },
    },
    axisY: {
      title: 'Amount ($)',
      includeZero: true,
      crosshair: {
        enabled: true,
      },
    },
    toolTip: {
      shared: true,
    },
    legend: {
      cursor: 'pointer',
      verticalAlign: 'bottom',
      horizontalAlign: 'left',
      dockInsidePlotArea: true,
    },
    data: [
      {
        type: 'line',
        markerType: 'square',
        xValueFormatString: 'DD MMM, YYYY',
        color: '#F08080',
        dataPoints: Spent_data,
      },
    ],
  });
  chart.render();

  var chartPie = new MNChart('chartContainerPie', {
    animationEnabled: true,
    responsive: true,
    title: {
      text: 'Spent/Category',
      horizontalAlign: 'left',
    },
    data: [
      {
        type: 'doughnut',
        startAngle: 60,
        //innerRadius: 60,
        indexLabelFontSize: 17,
        indexLabel: '{label} - #percent%',
        toolTipContent: '<b>{label}:</b> {y} (#percent%)',
        yValueFormatString: '#,##0.00$',
        cursor: 'pointer',
        click: (e) => window.mnShowSlice(e.dataPoint),
        dataPoints: Spent_Pie,
      },
    ],
  });
  chartPie.render();

  var chartbar = new MNChart('chartContainerBar', {
    animationEnabled: true,
    responsive: true,
    theme: 'light2', //"light1", "dark1", "dark2"
    title: {
      text: 'Spent Vs Target',
      fontSize: 20,
    },
    axisY: {
      interval: 20,
      suffix: '%',
    },
    axisX: {
      labelAutoFit: true,
      interval: 1,
    },
    toolTip: {
      shared: true,
    },
    data: [
      {
        type: 'stackedBar100',
        toolTipContent: '{label}<br><b>{name}:</b> {y} (#percent%)',
        showInLegend: true,
        name: 'Spent ',
        dataPoints: Subcat_spent,
      },
      {
        type: 'stackedBar100',
        toolTipContent: '<b>{name}:</b> {y} (#percent%)',
        showInLegend: true,
        name: 'Target Remaining',
        dataPoints: Subcat_spent_inverse,
      },
    ],
  });
  chartbar.options.height = Subcat_spent.length * 50;
  chartbar.render();

  const gridOptions = {
    // Row Data: The data to be displayed.
    rowData: [],
    // Column Definitions: Defines the columns to be displayed.
    columnDefs: [
      { field: 'Date', filter: true },
      { field: 'Description', filter: true },
      { field: 'Amount', filter: true },
      { field: 'In/Out', filter: true },
      { field: 'Category', filter: true },
    ],
  };

  const myGridElement = document.querySelector('#myGrid');
  gridApi = agGrid.createGrid(myGridElement, gridOptions);

  fetchTransData().then((Data) => {
    gridApi.setGridOption('rowData', Data);
    renderDashCards(Data);
  });
}

// Phones: the month's latest transactions as a short card list.
function renderDashCards(data) {
  const box = document.getElementById('mnDashCards');
  if (!box) return;
  box.replaceChildren();
  if (!data.length) {
    const p = document.createElement('div');
    p.className = 'mn-empty';
    p.innerHTML = '<h3>No transactions yet this month</h3><p>Upload a statement to see them here.</p>';
    box.append(p);
    return;
  }
  const IN = new Set(['income', 'transfer-in', 'refund or cashback']);
  for (const d of data.slice(0, 8)) {
    const card = document.createElement('a');
    card.className = 'mn-txcard mb-2 text-decoration-none';
    card.href = window.moneyNutUrl('/trans/view/?q=' + encodeURIComponent(d.Description));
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
    sub.textContent = String(d.Date).slice(0, 10) + ' · ' + d.Category;
    main.append(name, sub);
    const amt = document.createElement('span');
    const isIn = IN.has(d['In/Out']);
    amt.className = 'mn-txamt' + (isIn ? ' in' : '');
    amt.textContent = (isIn ? '+' : '') + window.mnMoney(d.Amount);
    card.append(icon, main, amt);
    box.append(card);
  }
}
initGrid();

window.addEventListener('load', function () {
  const loaderContainer = document.querySelector('.loader');
  // const content = document.querySelector('.main-content');
  setTimeout(() => {
    loaderContainer.style.display = 'none';
    // content.style.display = 'block';
  }, 1000);
});



// ---------- spending breakdown, trend filter, slice details

function csrf() {
  const c = document.cookie.split('; ').find((x) => x.startsWith('moneynut_csrftoken='));
  return c ? decodeURIComponent(c.split('=')[1]) : '';
}

async function fetchBreakdown(by) {
  const res = await fetch(window.moneyNutUrl(`/expense/dashboard/spent_breakdown/?by=${by}`));
  return res.ok ? res.json() : [];
}

document.getElementById('mnSetupClose')?.addEventListener('click', async () => {
  document.getElementById('mnSetup').remove();
  await fetch(window.moneyNutUrl('/expense/dashboard/hide_setup/'), { method: 'POST', headers: { 'X-CSRFToken': csrf() } });
});
