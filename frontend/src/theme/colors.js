/**
 * Every colour in the web app is defined here, and nowhere else.
 *
 * Only the files in src/theme/ import this module. Components use the MUI theme
 * (`color: 'text.secondary'`, `useTheme()`), and charts use theme/charts.js and
 * theme/heat.js. `npm run check:colors` fails if a colour is written anywhere else.
 */
export const colors = {
  brand: '#2e7d32',

  // State of something: up / down, pass / caution / fail.
  status: {
    success: '#2e7d32',
    error: '#d32f2f',
    warning: '#ed6c02',
    info: '#0288d1',
  },

  surface: {
    page: '#fafafa',
    paper: '#ffffff',
  },

  text: {
    primary: '#212121',
    secondary: '#616161',
    disabled: '#9e9e9e',
  },

  line: {
    divider: '#e7e7e7', // card borders, separators, chart grid lines
    axis: '#c2c2c2',
  },

  shadow: {
    card: 'rgba(0, 0, 0, 0.10)',
    bar: 'rgba(0, 0, 0, 0.12)',
  },

  chart: {
    // Categorical slots, validated for colour-vision deficiency. Assigned to coins
    // in a fixed order, so keep the order when changing a value.
    series: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2'],
    context: '#9a9a9a', // benchmarks and controls
    contextLight: '#c2c2c2',
    negative: '#dc3c3d', // bars below zero
  },

  // Heat tables: one blue ramp for positive values, a red one for negative values,
  // both leaving from a neutral grey.
  heat: {
    neutral: '#efefef',
    positive: ['#cce3fd', '#9dc8f7', '#6aabf1', '#257de0', '#1b64be', '#0e3d7e'],
    negativePole: '#c02c2d',
  },
};
