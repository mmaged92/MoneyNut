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

  var PALETTE = ['#0B6B53', '#5FB79A', '#F0A43A', '#4E6FBF', '#C8553D',
    '#8E6CC9', '#2A9D8F', '#E9C46A', '#6B7280', '#B4532A', '#3A86FF', '#9CA3AF'];

  // "#,##0.00$" -> {decimals: 2, prefix: '', suffix: '$'}
  function parseFormat(fmt) {
    if (!fmt) return null;
    var m = String(fmt).match(/^([^#0]*)[#,]*0(?:\.(0+))?(.*)$/);
    if (!m) return null;
    return { prefix: m[1] || '', decimals: m[2] ? m[2].length : 0, suffix: m[3] || '' };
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

  function MNChart(container, options) {
    this.container = typeof container === 'string' ? document.getElementById(container) : container;
    this.options = options || {};
    this.chart = null;
  }

  MNChart.prototype.destroy = function () {
    if (this.chart) { this.chart.destroy(); this.chart = null; }
  };

  MNChart.prototype.render = function () {
    if (!this.container || typeof Chart === 'undefined') return;
    var o = this.options;
    var series = (o.data || []).filter(Boolean);
    this.destroy();

    if (o.height) this.container.style.height = o.height + 'px';
    var canvas = this.container.querySelector('canvas.mn-chart');
    if (!canvas) {
      this.container.innerHTML = '';
      canvas = document.createElement('canvas');
      canvas.className = 'mn-chart';
      this.container.appendChild(canvas);
    }
    if (!this.container.style.position) this.container.style.position = 'relative';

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
      var color = s.color || PALETTE[si % PALETTE.length];
      var values = labels.map(function () { return null; });
      var raw = labels.map(function () { return null; });
      var colors = labels.map(function (_, i) { return isPie ? PALETTE[i % PALETTE.length] : color; });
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
        borderColor: isPie ? '#FFFFFF' : color,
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
        title: { display: !!a.title, text: a.title || '' },
        ticks: {
          callback: function (v) {
            // Axis ticks: whole numbers without decimals; the axis's own
            // prefix/suffix wins over the series' value format.
            var f = parseFormat(stacked100 ? '#,##0' : (a.valueFormatString || fmt)) || { prefix: '', suffix: '' };
            if (a.prefix || a.suffix) f = { prefix: '', suffix: '' };
            var t = f.prefix + '#,##0' + (Number.isInteger(v) ? '' : '.00') + f.suffix;
            return formatNumber(v, t, a.prefix, a.suffix);
          },
        },
        grid: { color: '#EEF0F3' },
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
        title: { display: !!(o.axisX && o.axisX.title), text: (o.axisX && o.axisX.title) || '' },
        grid: { display: false },
        stacked: stacked100,
        ticks: { autoSkip: !(o.axisX && o.axisX.interval === 1) },
      };
      if (hasY2) {
        scales.y2 = valueAxis(ax2, seriesFmt);
        scales.y2.position = horizontal ? 'top' : 'right';
        scales.y2.grid = { drawOnChartArea: false };
        if (horizontal) { scales.y2.axis = 'x'; }
      }
    }

    var showLegend = isPie || series.some(function (s) { return s.showInLegend; });
    var titleText = o.title && o.title.text;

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
            font: { size: (o.title && o.title.fontSize) || 16, weight: '600' },
            color: '#111827',
            padding: { bottom: 12 },
          },
          legend: {
            display: showLegend,
            position: isPie ? 'right' : 'bottom',
            labels: { usePointStyle: true, boxWidth: 8, color: '#374151' },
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

  window.MNChart = MNChart;
  window.MNCharts = { format: formatNumber };
})();
