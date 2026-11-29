/**
 * Chart styling and option builders. `setupCharts()` installs the shared look once, so the
 * builders below only describe what differs from chart to chart.
 */
import Highcharts from 'highcharts';
import HighchartsAccessibility from 'highcharts/modules/accessibility';
import { colors } from './colors';
import { FONT_FAMILY } from './typography';

const { chart, line, surface, text } = colors;

export const CHART_COLORS = {
  accent: chart.series[0],
  alternate: chart.series[1],
  context: chart.context,
  contextLight: chart.contextLight,
  negative: chart.negative,
};

/** Fixed colour per coin, following the configured universe order (never the ranking). */
export function coinColors(order) {
  const assigned = {};
  (order || []).forEach((symbol, i) => {
    assigned[symbol] = i < chart.series.length ? chart.series[i] : chart.context;
  });
  return assigned;
}

const labelStyle = { color: text.secondary, fontSize: '11px' };
const valueStyle = { color: text.primary, fontSize: '12px' };
const axisDefaults = {
  lineColor: line.axis,
  tickColor: line.axis,
  gridLineColor: line.divider,
  labels: { style: labelStyle },
  title: { style: labelStyle },
};

export function setupCharts() {
  // Keyboard navigation and screen-reader descriptions for every chart in the app.
  if (typeof HighchartsAccessibility === 'function') {
    HighchartsAccessibility(Highcharts);
  }
  Highcharts.setOptions({
    colors: chart.series,
    chart: { backgroundColor: surface.paper, style: { fontFamily: FONT_FAMILY }, spacingTop: 4 },
    title: { text: '', style: { color: text.primary, fontSize: '14px', fontWeight: '600' } },
    credits: { enabled: false },
    xAxis: axisDefaults,
    yAxis: axisDefaults,
    legend: {
      itemStyle: { color: text.secondary, fontWeight: 'normal', fontSize: '12px' },
      itemHoverStyle: { color: text.primary },
    },
    tooltip: { backgroundColor: surface.paper, borderColor: line.divider, style: valueStyle },
  });
}

const finite = (v) => v !== null && v !== undefined && Number.isFinite(v);

/** Multi-line time chart. series: [{ name, values, color }], ts: epoch ms. */
export function lineOptions({ ts, series, unit = '%', height = 300, decimals = 1 }) {
  return {
    chart: { type: 'line', height },
    xAxis: { type: 'datetime', crosshair: { color: line.axis, width: 1 } },
    yAxis: {
      title: { text: undefined },
      labels: { format: `{value}${unit}` },
      plotLines: [{ value: 0, color: line.axis, width: 1, zIndex: 2 }],
    },
    legend: {
      enabled: series.length > 1,
      align: 'left',
      verticalAlign: 'top',
      symbolWidth: 14,
      margin: 8,
      padding: 0,
    },
    tooltip: {
      shared: true,
      valueDecimals: decimals,
      valueSuffix: unit,
      xDateFormat: '%Y-%m-%d %H:%M UTC',
    },
    plotOptions: {
      series: {
        lineWidth: 2,
        animation: false,
        marker: { enabled: false, symbol: 'circle', radius: 4, lineColor: surface.paper, lineWidth: 2 },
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
    chart: { type: 'bar', height: clean.length * 30 + 56 },
    xAxis: {
      categories: clean.map((r) => r.label),
      tickLength: 0,
      labels: { style: valueStyle },
    },
    yAxis: {
      title: { text: undefined },
      labels: { format: '{value}%' },
      plotLines: [{ value: 0, color: line.axis, width: 1, zIndex: 3 }],
      maxPadding: 0.12,
      minPadding: 0.12,
    },
    legend: { enabled: false },
    tooltip: {
      headerFormat: '<span style="font-size:11px">{point.key}</span><br/>',
      pointFormatter() {
        return `<b>${signedPercent(this.y)}</b>`;
      },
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
          style: { ...valueStyle, fontWeight: 'normal', textOutline: 'none' },
        },
      },
    },
    series: [
      {
        name: 'Return',
        data: clean.map((r) => ({
          y: r.value * 100,
          color: r.color || (r.value >= 0 ? CHART_COLORS.accent : CHART_COLORS.negative),
        })),
      },
    ],
  };
}

/** Columns of correlation coefficients on a fixed -1 .. 1 scale. */
export function correlationOptions({ categories, values }) {
  return {
    chart: { type: 'column', height: 260 },
    title: { text: 'Correlation vs Base' },
    xAxis: { categories },
    yAxis: { title: { text: 'Correlation' }, min: -1, max: 1 },
    legend: { enabled: false },
    tooltip: {
      formatter() {
        if (this.point.y === null) return '<b>N/A</b>';
        return `<b>${this.point.y.toFixed(2)}</b>`;
      },
    },
    series: [{ name: 'Correlation', data: values, color: CHART_COLORS.accent }],
  };
}
