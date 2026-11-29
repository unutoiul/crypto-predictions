/** The MUI theme: palette, typography and the default look of shared components. */
import { createTheme } from '@mui/material/styles';
import { colors } from './colors';
import { FONT_FAMILY } from './typography';

export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: colors.brand },
    secondary: { main: colors.text.secondary },
    success: { main: colors.status.success },
    error: { main: colors.status.error },
    warning: { main: colors.status.warning },
    info: { main: colors.status.info },
    background: { default: colors.surface.page, paper: colors.surface.paper },
    text: colors.text,
    divider: colors.line.divider,
    // Not part of MUI: colours for hand-drawn charts (SVG).
    chart: {
      series: colors.chart.series,
      accent: colors.chart.series[0],
      negative: colors.chart.negative,
      axis: colors.line.axis,
    },
  },
  typography: {
    fontFamily: FONT_FAMILY,
    h4: { fontWeight: 600 },
    h6: { fontWeight: 600 },
  },
  components: {
    MuiCard: {
      styleOverrides: {
        root: {
          backgroundImage: 'none',
          boxShadow: `0px 2px 4px ${colors.shadow.card}`,
          borderRadius: 8,
        },
      },
    },
    MuiAppBar: {
      styleOverrides: {
        root: { boxShadow: `0px 1px 3px ${colors.shadow.bar}` },
      },
    },
    MuiTableCell: {
      styleOverrides: {
        head: { fontWeight: 600 },
      },
    },
  },
});

export default theme;
