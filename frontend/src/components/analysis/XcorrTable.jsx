import { Box, Tooltip } from '@mui/material';
import { XCORR_EDGES, heatCell } from '../../theme/heat';
import { explain } from '../../utils/termHelp';
import HelpLabel from '../common/HelpLabel';
import { HeatLegend, headCellSx, heatCellSx, heatTableStyle } from '../common/heatTable';

/** Cross-correlation of each coin with the leader at lags -5 .. +5 (rows: coins, columns: lags). */
function XcorrTable({ stats }) {
  const lags = stats.lags || [];
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <table style={heatTableStyle}>
        <thead>
          <tr>
            <Box component="th" sx={{ ...headCellSx, textAlign: 'left' }}>
              <HelpLabel label="Lag (minutes)" help={explain(
                'Each column shifts the times being compared. Zero means both coins moved in the same minute.',
                `−1 compares ${stats.leader} at 10:00 with the coin at 10:01. At +1 the coin comes first.`)} />
            </Box>
            {lags.map((lag) => (
              <Box component="th" key={lag} sx={headCellSx}>
                {lag > 0 ? `+${lag}` : lag}
              </Box>
            ))}
          </tr>
        </thead>
        <tbody>
          {stats.symbols.map((symbol) => (
            <tr key={symbol}>
              <Box component="th" sx={{ ...headCellSx, textAlign: 'left', color: 'text.primary', fontWeight: 600 }}>
                {symbol}
              </Box>
              {stats.xcorr[symbol].map((value, i) => (
                <Tooltip
                  key={lags[i]}
                  title={`${symbol}, lag ${lags[i]}: correlation ${value.toFixed(3)}${
                    lags[i] < 0 ? ` (${stats.leader} moved ${-lags[i]} min earlier)` : ''
                  }`}
                  arrow
                >
                  <Box component="td" tabIndex={0}
                    sx={heatCellSx(heatCell(value, XCORR_EDGES), lags[i] === stats.peak_lag[symbol])}>
                    {value.toFixed(3)}
                  </Box>
                </Tooltip>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <HeatLegend edges={XCORR_EDGES} suffix="· outlined cell = strongest lag" />
    </Box>
  );
}

export default XcorrTable;
