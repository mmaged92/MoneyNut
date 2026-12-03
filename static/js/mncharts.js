/*
 * MoneyNut charts: draws the CanvasJS-style chart options used across
 * MoneyNut with Chart.js (MIT licence, no watermark).
 *
 *   var chart = new MNChart('containerId', { title: {...}, data: [...] });
 *   chart.render();
 *
 * Supported subset: column, bar, line, stepLine, pie, doughnut,
 * stackedBar100 and waterfall series; dataPoints of {label|x, y, color};
 * axisY / axisY2 (axisYType: 'secondary'); prefix, suffix, minimum,
 * includeZero, interval; yValueFormatString; shared tool tips;
 * showInLegend / name / legendText; per-series click handlers that
 * receive { dataPoint, dataSeries } like CanvasJS did.
 * options.height and changes to options.* take effect on the next render().
 */
(function () {
  'use strict';

  var PALETTE_DARK = ['#2FA27E', '#7FD3B4', '#F2B45C', '#7E9BE0', '#E07A63',
    '#B094E3', '#4CC2B3', '#EDD38A', '#9AA3AD', '#D98A5E', '#6FA4FF', '#C2C8CF'];
  var PALETTE = ['#0B6B53', '#5FB79A', '#F0A43A', '#4E6FBF', '#C8553D',
    '#8E6CC9', '#2A9D8F', '#E9C46A', '#6B7280', '#B4532A', '#3A86FF', '#9CA3AF'];

  // "#,##0.00$" -> {decimals: 2, prefix: '', suffix: '$'}
  function parseFormat(fmt) {
    if (!fmt) return null;
    var m = String(fmt).match(/^([^#0]*)[#,]*0(?:\.([0#]+))?(.*)$/);
    if (!m) return null;
    // '0.00' = always 2 decimals, '0.##' = up to 2; money shows 2 either way ("2,524.50$").
    var suffix = (m[3] || '').trim();
    var decimals = m[2] ? (suffix.indexOf('$') >= 0 ? 2 : m[2].length) : 0;
    return { prefix: (m[1] || '').trim(), decimals: decimals, suffix: suffix };
  }

  function formatNumber(v, fmt, prefix, suffix) {
    if (v === null || v === undefined || v === '' || isNaN(v)) return '';
    var f = parseFormat(fmt) || { prefix: '', decimals: Math.abs(v) < 100 && v % 1 ? 2 : 0, suffix: '' };
    var s = Number(v).toLocaleString('en-US', {
      minimumFractionDigits: f.decimals, maximumFractionDigits: f.decimals,
    });
    return (prefix || '') + f.prefix + s + f.suffix + (suffix || '');
  }

  function pointValue(p) {
    if (!p) return null;
    var y = p.y;
    if (Array.isArray(y)) return y;
    return y === '' || y === undefined ? null : Number(y);
  }

  function labelOf(p, i) {
    if (p.label !== undefined) return p.label;
    if (p.x instanceof Date) return p.x.toLocaleDateString('en-CA', { day: '2-digit', month: 'short' });
    if (p.x !== undefined) return p.x;
    return String(i + 1);
  }

  var ALL = [];

  function token(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }

  function hasAnyValue(series) {
    return series.some(function (s) {
      return (s.dataPoints || []).some(function (p) {
        var v = pointValue(p);
        return Array.isArray(v) ? v.some(Boolean) : (v !== null && !isNaN(v) && Number(v) !== 0);
      });
    });
  }

  // Shown instead of an empty chart. The container can set
  // data-empty-title, data-empty-text and data-empty-template (id of a <template>).
  function showEmpty(container, o) {
    var d = container.dataset || {};
    var title = d.emptyTitle || (o.mnEmpty && o.mnEmpty.title) || 'Nothing to show yet';
    var text = d.emptyText || (o.mnEmpty && o.mnEmpty.text) || 'This chart fills in once there is data for this period.';
    container.innerHTML = '';
    var box = document.createElement('div');
    box.className = 'mn-empty';
    box.innerHTML = '<div class="mn-empty-icon" aria-hidden="true"><i class="fa-solid fa-chart-simple"></i></div><h3></h3><p></p>';
    box.querySelector('h3').textContent = title;
    box.querySelector('p').textContent = text;
    var tpl = d.emptyTemplate && document.getElementById(d.emptyTemplate);
    if (tpl && tpl.content) box.appendChild(tpl.content.cloneNode(true));
    container.appendChild(box);
  }

  function MNChart(container, options) {
    this.container = typeof container === 'string' ? document.getElementById(container) : container;
    this.options = options || {};
    this.chart = null;
    this.rendered = false;
    ALL.push(this);
  }

  MNChart.prototype.destroy = function () {
    if (this.chart) { this.chart.destroy(); this.chart = null; }
  };

  MNChart.prototype.render = function () {
    if (!this.container || typeof Chart === 'undefined') return;
    var o = this.options;
    var series = (o.data || []).filter(Boolean);
    this.destroy();
    this.rendered = true;

    if (o.height) this.container.style.height = o.height + 'px';
    if (!this.container.style.position) this.container.style.position = 'relative';
    // A "spent vs target" chart is empty when nothing is spent yet, even
    // though the remaining-target series has values.
    var measured = series.some(function (s) { return s.type === 'stackedBar100'; }) ? series.slice(0, 1) : series;
    if (!hasAnyValue(measured)) { showEmpty(this.container, o); return; }
    var canvas = this.container.querySelector('canvas.mn-chart');
    if (!canvas) {
      this.container.innerHTML = '';
      canvas = document.createElement('canvas');
      canvas.className = 'mn-chart';
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', (o.title && o.title.text) || 'Chart');
      this.container.appendChild(canvas);
    }
    var C = {
      text: token('--mn-text-2', '#374151'),
      title: token('--mn-text', '#111827'),
      grid: token('--mn-grid', '#EEF0F3'),
      surface: token('--mn-surface', '#FFFFFF'),
    };
    var narrow = this.container.clientWidth < 460;
    var PAL = window.mnIsDark && window.mnIsDark() ? PALETTE_DARK : PALETTE;

    var first = series[0] || {};
    var kind = first.type || 'column';
    var isPie = kind === 'pie' || kind === 'doughnut';
    var labels = [];
    var seen = {};
    series.forEach(function (s) {
      (s.dataPoints || []).forEach(function (p, i) {
        var l = labelOf(p, i);
        if (!seen.hasOwnProperty(l)) { seen[l] = labels.length; labels.push(l); }
      });
    });

    var horizontal = series.some(function (s) { return s.type === 'bar' || s.type === 'stackedBar100'; });
    var stacked100 = series.some(function (s) { return s.type === 'stackedBar100'; });
    var totals = labels.map(function () { return 0; });
    if (stacked100) {
      series.forEach(function (s) {
        (s.dataPoints || []).forEach(function (p, i) { totals[seen[labelOf(p, i)]] += Math.abs(pointValue(p) || 0); });
      });
    }
    var hasY2 = series.some(function (s) { return s.axisYType === 'secondary'; });

    var datasets = series.map(function (s, si) {
      // The design palette replaces the colours old pages hard-coded.
      var color = PAL[si % PAL.length];
      var values = labels.map(function () { return null; });
      var raw = labels.map(function () { return null; });
      var colors = labels.map(function (_, i) { return isPie ? PAL[i % PAL.length] : color; });
      var running = 0;
      (s.dataPoints || []).forEach(function (p, i) {
        var idx = seen[labelOf(p, i)];
        var v = pointValue(p);
        raw[idx] = v;
        if (p.color) colors[idx] = p.color;
        if (s.type === 'waterfall') {
          var start = running;
          running += v || 0;
          values[idx] = [start, running];
          if (!p.color) colors[idx] = (v || 0) >= 0 ? '#5FB79A' : '#C8553D';
        } else if (s.type === 'stackedBar100') {
          values[idx] = totals[idx] ? (Math.abs(v || 0) / totals[idx]) * 100 : 0;
        } else {
          values[idx] = v;
        }
      });
      var ds = {
        label: s.legendText || s.name || (o.title && o.title.text) || '',
        data: values,
        mnRaw: raw,
        mnSeries: s,
        backgroundColor: isPie || s.type === 'column' || s.type === 'bar' || s.type === 'waterfall' ? colors : color,
        borderColor: isPie ? C.surface : color,
        borderWidth: isPie ? 2 : (s.lineThickness || 2),
      };
      if (s.type === 'line' || s.type === 'stepLine') {
        ds.type = 'line';
        ds.stepped = s.type === 'stepLine';
        ds.fill = false;
        ds.tension = 0.25;
        ds.pointRadius = s.markerSize !== undefined ? Math.min(s.markerSize, 4) : 2;
        ds.spanGaps = false;
      } else if (!isPie) {
        ds.type = 'bar';
        ds.borderRadius = 4;
        if (s.dataPointWidth) ds.maxBarThickness = Math.max(s.dataPointWidth * 2, 6);
      }
      if (hasY2) ds[horizontal ? 'xAxisID' : 'yAxisID'] = s.axisYType === 'secondary' ? 'y2' : 'y';
      return ds;
    });

    var ax = o.axisY || {};
    var ax2 = o.axisY2 || {};
    var seriesFmt = first.yValueFormatString;

    function valueAxis(a, fmt) {
      var axis = {
        beginAtZero: a.includeZero !== false,
        title: { display: !!a.title, text: a.title || '', color: C.text },
        border: { display: false },
        ticks: {
          color: C.text,
          callback: function (v) {
            // Axis ticks: whole numbers without decimals; the axis's own
            // prefix/suffix wins over the series' value format.
            var f = parseFormat(stacked100 ? '#,##0' : (a.valueFormatString || fmt)) || { prefix: '', suffix: '' };
            if (a.prefix || a.suffix) f = { prefix: '', suffix: '' };
            var t = f.prefix + '#,##0' + (Number.isInteger(v) ? '' : '.00') + f.suffix;
            return formatNumber(v, t, a.prefix, a.suffix);
          },
        },
        grid: { color: C.grid },
      };
      if (a.minimum !== undefined) axis.min = a.minimum;
      if (a.maximum !== undefined) axis.max = a.maximum;
      if (stacked100) { axis.min = 0; axis.max = 100; axis.stacked = true; }
      return axis;
    }

    var scales = {};
    if (!isPie) {
      var valueKey = horizontal ? 'x' : 'y';
      var catKey = horizontal ? 'y' : 'x';
      scales[valueKey] = valueAxis(ax, seriesFmt);
      scales[catKey] = {
        title: { display: !!(o.axisX && o.axisX.title), text: (o.axisX && o.axisX.title) || '', color: C.text },
        grid: { display: false },
        border: { color: C.grid },
        stacked: stacked100,
        ticks: { color: C.text, autoSkip: !(o.axisX && o.axisX.interval === 1) },
      };
      // A second axis whose series are all empty is hidden instead of showing 0–1.
      var y2HasData = hasY2 && hasAnyValue(series.filter(function (s) { return s.axisYType === 'secondary'; }));
      if (hasY2) {
        scales.y2 = valueAxis(ax2, seriesFmt);
        scales.y2.display = y2HasData;
        scales.y2.position = horizontal ? 'top' : 'right';
        scales.y2.grid = { drawOnChartArea: false };
        if (horizontal) { scales.y2.axis = 'x'; }
      }
    }

    var showLegend = (isPie || series.some(function (s) { return s.showInLegend; })) && !(o.legend && o.legend.hidden);
    // Pages with their own panel heading don't need the chart's title too.
    var card = this.container.closest('.card');
    var titleText = card && card.querySelector('.mn-panel-head') ? '' : (o.title && o.title.text);

    var config = {
      type: isPie ? kind : (series.every(function (s) { return s.type === 'line' || s.type === 'stepLine'; }) ? 'line' : 'bar'),
      data: { labels: labels, datasets: datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: o.animationEnabled === false ? false : { duration: 400 },
        indexAxis: horizontal ? 'y' : 'x',
        interaction: o.toolTip && o.toolTip.shared ? { mode: 'index', intersect: false } : { mode: 'nearest', intersect: true },
        cutout: kind === 'doughnut' ? '60%' : 0,
        rotation: isPie && first.startAngle ? first.startAngle + 90 : 0,
        scales: scales,
        plugins: {
          title: {
            display: !!titleText,
            text: titleText || '',
            align: o.title && o.title.horizontalAlign === 'left' ? 'start' : 'center',
            font: { size: Math.min((o.title && o.title.fontSize) || 15, 16), weight: '600' },
            color: C.title,
            padding: { bottom: 12 },
          },
          legend: {
            display: showLegend,
            position: isPie && !narrow ? 'right' : 'bottom',
            labels: {
              usePointStyle: true, boxWidth: 8, color: C.text,
              // Series with no data (e.g. Income when one category is picked) stay out of the legend.
              filter: function (item, data) {
                if (isPie) return true;
                var ds = data.datasets[item.datasetIndex];
                return !ds || ds.data.some(function (v) { return v !== null && v !== undefined; });
              },
            },
          },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                var ds = ctx.dataset;
                var s = ds.mnSeries || {};
                var v = ds.mnRaw ? ds.mnRaw[ctx.dataIndex] : ctx.parsed;
                var name = isPie ? ctx.label : (ds.label || '');
                var text = formatNumber(v, s.yValueFormatString || ax.valueFormatString, s.yValueFormatString ? '' : ax.prefix, s.yValueFormatString ? '' : ax.suffix);
                if (isPie || s.type === 'stackedBar100') {
                  var total = isPie ? ds.data.reduce(function (a, b) { return a + (Number(b) || 0); }, 0) : 100;
                  var pct = isPie ? (total ? (Number(v) / total) * 100 : 0) : ctx.parsed.x;
                  text += ' (' + Number(pct).toFixed(1) + '%)';
                }
                return name ? name + ': ' + text : text;
              },
            },
          },
        },
        onClick: function (evt, elements) {
          if (!elements || !elements.length) return;
          var el = elements[0];
          var ds = datasets[el.datasetIndex];
          var s = ds && ds.mnSeries;
          if (!s || typeof s.click !== 'function') return;
          var label = labels[el.index];
          var dp = (s.dataPoints || []).find(function (p, i) { return labelOf(p, i) === label; });
          if (dp) s.click({ dataPoint: dp, dataSeries: s, chart: this });
        },
        onHover: function (evt, elements) {
          var target = evt.native && evt.native.target;
          if (!target) return;
          var clickable = elements && elements.length && datasets[elements[0].datasetIndex] &&
            typeof datasets[elements[0].datasetIndex].mnSeries.click === 'function';
          target.style.cursor = clickable ? 'pointer' : 'default';
        },
      },
    };

    this.chart = new Chart(canvas, config);
  };

  if (typeof Chart !== 'undefined') {
    Chart.defaults.font.family = "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif";
    Chart.defaults.color = '#4B5563';
  }

  // Redraw every chart in the new colours when light/dark mode changes.
  window.addEventListener('mn-theme', function () {
    ALL.forEach(function (c) { if (c.rendered && document.body.contains(c.container)) c.render(); });
  });

  window.MNChart = MNChart;
  window.MNCharts = { format: formatNumber };
})();
