/**
 * Shared formatting, colours and Highcharts option builders for the research views.
 *
 * Colours: one validated categorical palette (fixed slot per coin, never by rank),
 * one blue ramp for magnitude, blue/red around a grey midpoint for signed values.
 */

export const INK = '#191919';
export const INK2 = '#666666';
export const GRID = '#e7e7e7';
export const AXIS = '#c2c2c2';
export const CONTEXT = '#9a9a9a';
export const CONTEXT_LIGHT = '#c2c2c2';
export const NEGATIVE = '#dc3c3d';
export const SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2'];
export const ACCENT = SERIES[0];

const BLUE_STEPS = ['#cce3fd', '#9dc8f7', '#6aabf1', '#257de0', '#1b64be', '#0e3d7e'];
const mix = (a, b, t) => {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return `#${pa.map((x, i) => Math.round(x + (pb[i] - x) * t).toString(16).padStart(2, '0')).join('')}`;
};
const RED_STEPS = [0.18, 0.34, 0.5, 0.68, 0.84, 1.0].map((t) => mix('#efefef', '#c02c2d', t));
export const NEUTRAL_CELL = '#efefef';

export const XCORR_EDGES = [0.02, 0.05, 0.1, 0.2, 0.4, 0.7];
export const SHARE_EDGES = [0.02, 0.1, 0.25, 0.5, 0.75, 0.9];

/** Background / text colour of a heat cell: binned magnitude, blue for positive, red for negative. */
export function heatCell(value, edges, scale = 1) {
  if (value === null || value === undefined || !Number.isFinite(value) || scale <= 0) {
    return { background: NEUTRAL_CELL, color: INK };
  }
  const magnitude = Math.abs(value / scale);
  const level = Math.min(edges.filter((e) => magnitude >= e).length, 6);
  if (level === 0) return { background: NEUTRAL_CELL, color: INK };
  const steps = value > 0 ? BLUE_STEPS : RED_STEPS;
  return { background: steps[level - 1], color: level >= 4 ? '#ffffff' : INK };
}

export const heatLegendSteps = (edges) => [
  { background: NEUTRAL_CELL, label: `below ${edges[0]}` },
  ...edges.map((e, i) => ({ background: BLUE_STEPS[i], label: `${e}+` })),
  { background: RED_STEPS[2], label: 'negative' },
];

/** Fixed colour per coin, following the configured universe order. */
export function coinColors(order) {
  const colors = {};
  (order || []).forEach((symbol, i) => {
    colors[symbol] = i < SERIES.length ? SERIES[i] : CONTEXT;
  });
  return colors;
}

const finite = (v) => v !== null && v !== undefined && Number.isFinite(v);

export function pct(value, digits = 1, signed = true) {
  if (!finite(value)) return '–';
  const text = (value * 100).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${signed && value > 0 ? '+' : ''}${text}%`;
}

export function num(value, digits = 2) {
  if (!finite(value)) return '–';
  return value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function intFmt(value) {
  return finite(value) ? Math.round(value).toLocaleString() : '–';
}

export function thr(value) {
  if (!finite(value)) return '–';
  return `${value >= 0 ? '+' : ''}${value.toFixed(4)}`;
}

export function pValue(value) {
  if (!finite(value)) return '–';
  if (value === 0) return '< 1e-300';
  return value < 0.001 ? value.toExponential(1) : value.toFixed(3);
}

/** Text colour for a signed result, using the app theme's up / down colours. */
export const signColor = (value) => {
  if (!finite(value) || value === 0) return 'text.primary';
  return value > 0 ? 'success.main' : 'error.main';
};

export const STATUS = {
  survives: { label: 'Survives', severity: 'success' },
  paper_only: { label: 'Paper-only', severity: 'warning' },
  no_edge: { label: 'No edge', severity: 'error' },
};

const FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
const labelStyle = { color: INK2, fontSize: '11px' };

/** Multi-line time chart. series: [{ name, values, color }], ts: epoch ms. */
export function lineOptions({ ts, series, unit = '%', height = 300, decimals = 1 }) {
  return {
    chart: { type: 'line', height, backgroundColor: '#ffffff', style: { fontFamily: FONT }, spacingTop: 4 },
    title: { text: undefined },
    credits: { enabled: false },
    xAxis: {
      type: 'datetime',
      lineColor: AXIS,
      tickColor: AXIS,
      labels: { style: labelStyle },
      crosshair: { color: AXIS, width: 1 },
    },
    yAxis: {
      title: { text: undefined },
      gridLineColor: GRID,
      labels: { format: `{value}${unit}`, style: labelStyle },
      plotLines: [{ value: 0, color: AXIS, width: 1, zIndex: 2 }],
    },
    legend: {
      enabled: series.length > 1,
      align: 'left',
      verticalAlign: 'top',
      itemStyle: { color: INK2, fontWeight: 'normal', fontSize: '12px' },
      symbolWidth: 14,
      margin: 8,
      padding: 0,
    },
    tooltip: {
      shared: true,
      valueDecimals: decimals,
      valueSuffix: unit,
      xDateFormat: '%Y-%m-%d %H:%M UTC',
      backgroundColor: '#ffffff',
      borderColor: 'rgba(11,11,11,0.10)',
      style: { color: INK, fontSize: '12px' },
    },
    plotOptions: {
      series: {
        lineWidth: 2,
        animation: false,
        marker: { enabled: false, symbol: 'circle', radius: 4, lineColor: '#ffffff', lineWidth: 2 },
        states: { hover: { lineWidthPlus: 0 }, inactive: { opacity: 0.35 } },
      },
    },
    series: series
      .filter((s) => s.values && s.values.length)
      .map((s) => ({ name: s.name, color: s.color, data: ts.map((t, i) => [t, s.values[i]]) })),
  };
}

// Highcharts format strings have no sign flag, so signed labels are built here.
const signedPercent = (y) => `${y > 0 ? '+' : ''}${y.toFixed(1)}%`;

/** Horizontal bars from a zero baseline. rows: [{ label, value (fraction), color? }]. */
export function barOptions({ rows }) {
  const clean = rows.filter((r) => finite(r.value));
  return {
    chart: {
      type: 'bar',
      height: clean.length * 30 + 56,
      backgroundColor: '#ffffff',
      style: { fontFamily: FONT },
      spacingTop: 4,
    },
    title: { text: undefined },
    credits: { enabled: false },
    xAxis: {
      categories: clean.map((r) => r.label),
      lineColor: AXIS,
      tickLength: 0,
      labels: { style: { color: INK, fontSize: '12px' } },
    },
    yAxis: {
      title: { text: undefined },
      gridLineColor: GRID,
      labels: { format: '{value}%', style: labelStyle },
      plotLines: [{ value: 0, color: AXIS, width: 1, zIndex: 3 }],
      maxPadding: 0.12,
      minPadding: 0.12,
    },
    legend: { enabled: false },
    tooltip: {
      headerFormat: '<span style="font-size:11px">{point.key}</span><br/>',
      pointFormatter() {
        return `<b>${signedPercent(this.y)}</b>`;
      },
      backgroundColor: '#ffffff',
      borderColor: 'rgba(11,11,11,0.10)',
      style: { color: INK, fontSize: '12px' },
    },
    plotOptions: {
      bar: {
        pointWidth: 16,
        borderWidth: 0,
        borderRadius: 4,
        animation: false,
        states: { hover: { brightness: 0.12 } },
        dataLabels: {
          enabled: true,
          formatter() {
            return signedPercent(this.y);
          },
          style: { color: INK, fontWeight: 'normal', fontSize: '12px', textOutline: 'none' },
        },
      },
    },
    series: [
      {
        name: 'Return',
        data: clean.map((r) => ({ y: r.value * 100, color: r.color || (r.value >= 0 ? ACCENT : NEGATIVE) })),
      },
    ],
  };
}

export const utcDateTime = (ms) => (ms ? `${new Date(ms).toISOString().slice(0, 16).replace('T', ' ')} UTC` : '–');
