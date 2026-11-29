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
const topLegend = { align: 'left', verticalAlign: 'top', symbolWidth: 14, margin: 8, padding: 0 };
const dotMarker = { symbol: 'circle', radius: 4, lineColor: surface.paper, lineWidth: 2 };
// A value label always sits past the end of its bar, never on the fill, where it would be hard to read.
const outsideLabels = { inside: false, crop: false, overflow: 'allow' };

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

// Highcharts format strings have no sign flag, so signed labels are built here.
const signedPercent = (y, digits = 1) => `${y > 0 ? '+' : ''}${y.toFixed(digits)}%`;
const fixed = (digits, suffix = '') => (y) => `${y.toFixed(digits)}${suffix}`;

/** Ready-made value formats for the builders below. Values arrive in display units (12.5 for 12.5%). */
export const VALUE_FORMATS = {
  signedPercent: (y) => signedPercent(y),
  percent: fixed(1, '%'),
  wholePercent: fixed(0, '%'),
  signedPercent2: (y) => signedPercent(y, 2),
  times: fixed(1, '×'),
  points: (y) => `${y > 0 ? '+' : ''}${y.toFixed(1)} pts`,
  bps: fixed(1, ' bps'),
  score: fixed(3),
};

const tooltipRow = (color, name, value) =>
  `<span style="color:${color}">●</span> ${name}: <b>${value}</b><br/>`;

/** Smallest multiple drawn on a growth axis: a total loss still needs a place on a log scale. */
const GROWTH_FLOOR = 0.001;

/**
 * Multi-line time chart. series: [{ name, values, color }] in percent, ts: epoch ms.
 * With `growth` the same cumulative returns are drawn as the value of 1 unit invested on a
 * logarithmic axis, so a line at -96% and one at +5,000% can both be read.
 */
export function lineOptions({ ts, series, unit = '%', height = 300, decimals = 1, growth = false }) {
  const shown = series.filter((s) => s.values && s.values.length);
  const y = growth ? (v) => Math.max(1 + v / 100, GROWTH_FLOOR) : (v) => v;
  return {
    chart: { type: 'line', height },
    xAxis: { type: 'datetime', crosshair: { color: line.axis, width: 1 } },
    yAxis: growth
      ? {
        type: 'logarithmic',
        title: { text: undefined },
        labels: { formatter() { return `${Highcharts.numberFormat(this.value, this.value < 1 ? 2 : 0)}×`; } },
        plotLines: [{ value: 1, color: line.axis, width: 1, zIndex: 2 }],
      }
      : {
        title: { text: undefined },
        labels: { format: `{value}${unit}` },
        plotLines: [{ value: 0, color: line.axis, width: 1, zIndex: 2 }],
      },
    legend: { ...topLegend, enabled: shown.length > 1 },
    tooltip: growth
      ? {
        shared: true,
        xDateFormat: '%Y-%m-%d %H:%M UTC',
        pointFormatter() {
          return tooltipRow(this.color, this.series.name, signedPercent((this.y - 1) * 100, decimals));
        },
      }
      : { shared: true, valueDecimals: decimals, valueSuffix: unit, xDateFormat: '%Y-%m-%d %H:%M UTC' },
    plotOptions: {
      series: {
        lineWidth: 2,
        animation: false,
        marker: { ...dotMarker, enabled: false },
        states: { hover: { lineWidthPlus: 0 }, inactive: { opacity: 0.35 } },
      },
    },
    series: shown.map((s) => ({ name: s.name, color: s.color, data: ts.map((t, i) => [t, y(s.values[i])]) })),
  };
}

/** Horizontal bars from a zero baseline. rows: [{ label, value (fraction), color? }]. */
export function barOptions({ rows }) {
  const clean = rows.filter((r) => finite(r.value));
  return {
    chart: { type: 'bar', height: clean.length * 30 + 56, spacingRight: 36 },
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
      tickPixelInterval: 90,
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
          ...outsideLabels,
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

/**
 * Bars for one or several series side by side, one group per category.
 * series: [{ name, color, values }] with one value per category, in display units.
 * `format` writes a value in labels and tooltips; `baseline` is the value bars grow from
 * (0.5 for an AUC, where one half means "no information"). `vertical` draws columns.
 * `marks`: [{ value, label }] draws labelled reference levels across the plot.
 */
export function groupedBarOptions({
  categories, series, format = VALUE_FORMATS.signedPercent, axisSuffix = '%', baseline = 0, min, max,
  labels = true, vertical = false, height, marks = [], axisTitle,
}) {
  const barWidth = vertical ? 14 : [16, 11, 9][Math.min(series.length, 3) - 1];
  const groupHeight = series.length * (barWidth + 3) + 14;
  return {
    chart: {
      type: vertical ? 'column' : 'bar',
      height: height || (vertical ? 280 : categories.length * groupHeight + 78),
      spacingRight: vertical ? 10 : 36,
    },
    xAxis: {
      categories,
      tickLength: 0,
      title: { text: axisTitle },
      labels: { style: vertical ? labelStyle : valueStyle },
    },
    yAxis: {
      title: { text: undefined },
      labels: { format: `{value}${axisSuffix}` },
      plotLines: [
        { value: baseline, color: line.axis, width: 1, zIndex: 3 },
        // levels the bars are read against, such as the cost a trade has to beat
        ...marks.map((mark) => ({
          value: mark.value, color: text.secondary, width: 1, zIndex: 4,
          label: { text: mark.label, align: 'left', x: 4, y: mark.value >= baseline ? -5 : 13, style: labelStyle },
        })),
      ],
      min,
      max,
      maxPadding: labels ? 0.12 : 0.04,
      minPadding: labels ? 0.12 : 0.04,
      tickPixelInterval: 90,
    },
    legend: { ...topLegend, enabled: series.length > 1 },
    tooltip: {
      shared: true,
      headerFormat: '<span style="font-size:11px">{point.key}</span><br/>',
      pointFormatter() {
        return tooltipRow(this.color, this.series.name, format(this.y));
      },
    },
    plotOptions: {
      series: {
        threshold: baseline,
        pointWidth: barWidth,
        groupPadding: 0.12,
        borderWidth: 0,
        borderRadius: 3,
        animation: false,
        states: { hover: { brightness: 0.12 }, inactive: { opacity: 0.5 } },
        dataLabels: {
          ...outsideLabels,
          enabled: labels,
          formatter() {
            return format(this.y);
          },
          style: { ...labelStyle, color: text.primary, fontWeight: 'normal', textOutline: 'none' },
        },
      },
    },
    series: series.map((s) => ({
      name: s.name,
      color: s.color,
      // a value may carry its own colour: { y, color }, to set one bar apart from the rest
      data: s.values.map((v) => {
        if (v && typeof v === 'object') return finite(v.y) ? { y: v.y, color: v.color } : null;
        return finite(v) ? v : null;
      }),
    })),
  };
}

/**
 * Lines or dots over a numeric (or category) x axis.
 * series: [{ name, color, points: [[x, y]] | [{ x, y, name }], kind: 'line' | 'dots' | 'reference', radius }]
 * `x` and `y`: { title, suffix, format, min, max, tick, mark: { value, label } }.
 */
export function xyOptions({ series, x = {}, y = {}, categories, height = 280, pointLabel }) {
  const formatX = x.format || ((v) => `${v}${x.suffix || ''}`);
  const formatY = y.format || ((v) => `${v}${y.suffix || ''}`);
  const mark = (axis) => (axis.mark
    ? [{
      value: axis.mark.value,
      color: line.axis,
      width: 1,
      zIndex: 2,
      label: axis.mark.label ? { text: axis.mark.label, style: labelStyle, rotation: 0, y: 12 } : undefined,
    }]
    : []);
  return {
    chart: { type: 'line', height },
    xAxis: {
      categories,
      title: { text: x.title },
      labels: { format: `{value}${x.suffix || ''}` },
      min: x.min,
      max: x.max,
      tickInterval: x.tick,
      minPadding: 0.05,
      maxPadding: 0.05,
      plotLines: mark(x),
      crosshair: { color: line.axis, width: 1 },
    },
    yAxis: {
      title: { text: y.title },
      labels: { format: `{value}${y.suffix || ''}` },
      min: y.min,
      max: y.max,
      tickInterval: y.tick,
      plotLines: mark(y),
    },
    legend: { ...topLegend, enabled: series.filter((s) => s.kind !== 'reference' || s.name).length > 1 },
    tooltip: {
      headerFormat: '',
      pointFormatter() {
        const label = pointLabel ? pointLabel(this) : (this.name || this.series.name);
        const where = categories ? this.category : formatX(this.x);
        return `<span style="color:${this.color}">●</span> ${label}<br/>${x.title || 'x'}: <b>${where}</b><br/>`
          + `${y.title || 'y'}: <b>${formatY(this.y)}</b>`;
      },
    },
    plotOptions: {
      series: {
        animation: false,
        lineWidth: 2,
        marker: { ...dotMarker, enabled: false },
        states: { hover: { lineWidthPlus: 0 }, inactive: { opacity: 0.35 } },
      },
    },
    series: series.map((s) => {
      if (s.kind === 'reference') {
        // what the plot would look like with nothing to see: thin, grey, not interactive
        return {
          name: s.name, data: s.points, color: line.axis, lineWidth: 1, enableMouseTracking: false,
          marker: { enabled: false }, showInLegend: Boolean(s.name), zIndex: 1,
        };
      }
      if (s.kind === 'dots') {
        // Highcharts wants points in x order, also when no line joins them
        const byX = [...s.points].sort((a, b) => (a.x ?? a[0]) - (b.x ?? b[0]));
        return {
          name: s.name, data: byX, color: s.color, lineWidth: 0, zIndex: s.radius ? 4 : 3,
          marker: { ...dotMarker, enabled: true, radius: s.radius || 4 },
          states: { hover: { lineWidthPlus: 0 }, inactive: { opacity: 0.6 } },
        };
      }
      return {
        name: s.name, data: s.points, color: s.color, zIndex: 3,
        marker: { ...dotMarker, enabled: Boolean(s.markers) },
      };
    }),
  };
}

/**
 * The leader's latest bars as multiples of its usual move, with the impact threshold marked.
 * points: [[time ms, score | null]]. A bar beyond the threshold is an impact and takes the
 * colour of its direction; the others stay grey.
 */
export function impactOptions({ points, threshold, height = 104 }) {
  const colorOf = (score) => {
    if (Math.abs(score) < threshold) return CHART_COLORS.contextLight;
    return score > 0 ? CHART_COLORS.accent : CHART_COLORS.negative;
  };
  const mark = (value) => ({ value, color: text.secondary, width: 1, dashStyle: 'Dash', zIndex: 3 });
  return {
    chart: { type: 'column', height, spacing: [6, 2, 4, 2] },
    xAxis: { type: 'datetime', labels: { enabled: false }, tickLength: 0, lineWidth: 0 },
    yAxis: {
      title: { text: undefined },
      labels: { enabled: false },
      gridLineWidth: 0,
      softMin: -threshold * 1.3,
      softMax: threshold * 1.3,
      plotLines: [{ value: 0, color: line.axis, width: 1, zIndex: 2 }, mark(threshold), mark(-threshold)],
    },
    legend: { enabled: false },
    tooltip: {
      xDateFormat: 'bar closed %H:%M UTC',
      pointFormatter() {
        return `<b>${this.y > 0 ? '+' : ''}${this.y.toFixed(1)}×</b> the usual move`;
      },
    },
    plotOptions: { column: { borderWidth: 0, pointPadding: 0.08, groupPadding: 0, animation: false, threshold: 0 } },
    series: [{
      name: 'Bar',
      data: points.filter((point) => finite(point[1])).map(([x, y]) => ({ x, y, color: colorOf(y) })),
    }],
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
