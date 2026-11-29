/** Colour scales of the heat tables: binned magnitude, blue for positive, red for negative. */
import { colors } from './colors';

const { neutral, positive, negativePole } = colors.heat;

const mix = (a, b, t) => {
  const pa = [1, 3, 5].map((i) => parseInt(a.slice(i, i + 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.slice(i, i + 2), 16));
  return `#${pa.map((x, i) => Math.round(x + (pb[i] - x) * t).toString(16).padStart(2, '0')).join('')}`;
};
const negative = [0.18, 0.34, 0.5, 0.68, 0.84, 1.0].map((t) => mix(neutral, negativePole, t));

/** Bin edges for correlations, and for shares of the largest absolute value in a grid. */
export const XCORR_EDGES = [0.02, 0.05, 0.1, 0.2, 0.4, 0.7];
export const SHARE_EDGES = [0.02, 0.1, 0.25, 0.5, 0.75, 0.9];
/** Bin edges for a classifier's AUC, counted from 0.5 (a coin flip). */
export const AUC_EDGES = [0.01, 0.03, 0.05, 0.08, 0.11, 0.15];

/** Correlation bins for a short sample: everything below the noise floor stays neutral. */
export const xcorrEdgesAbove = (floor) => XCORR_EDGES.filter((edge) => edge >= (floor || 0));

/** Background and text colour of one cell. */
export function heatCell(value, edges, scale = 1) {
  const empty = { background: neutral, color: colors.text.primary };
  if (value === null || value === undefined || !Number.isFinite(value) || scale <= 0) return empty;
  const magnitude = Math.abs(value / scale);
  const level = Math.min(edges.filter((e) => magnitude >= e).length, positive.length);
  if (level === 0) return empty;
  const steps = value > 0 ? positive : negative;
  // the three darkest steps need light text
  return { background: steps[level - 1], color: level >= 4 ? colors.surface.paper : colors.text.primary };
}

/** Legend entries for a scale; `format` turns a bin edge into its label. */
export function heatLegendSteps(edges, format = String, negativeLabel = 'negative') {
  return [
    { background: neutral, label: `below ${format(edges[0])}` },
    ...edges.map((edge, i) => ({ background: positive[i], label: `${format(edge)}+` })),
    { background: negative[2], label: negativeLabel },
  ];
}
