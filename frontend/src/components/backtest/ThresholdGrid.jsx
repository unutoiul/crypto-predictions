import { Box, Tooltip } from '@mui/material';
import { SHARE_EDGES, heatCell } from '../../theme/heat';
import { pct, thr } from '../../utils/format';
import { explain } from '../../utils/termHelp';
import HelpLabel from '../common/HelpLabel';
import { HeatLegend, headCellSx, heatCellSx, heatTableStyle } from '../common/heatTable';

const asPercent = (share) => `${Math.round(share * 100)}%`;

/** Entry x hold threshold grid coloured by its share of the largest absolute value. */
function ThresholdGrid({ table, best, valueKey = 'mean_return', showLegend = true }) {
  const entries = [...new Set(table.map((r) => r.entry))].sort((a, b) => a - b);
  const holds = [...new Set(table.map((r) => r.hold))].sort((a, b) => a - b);
  const lookup = new Map(table.map((r) => [`${r.entry}|${r.hold}`, r[valueKey]]));
  const scale = Math.max(0, ...table.map((r) => Math.abs(r[valueKey] ?? 0)));
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <table style={heatTableStyle}>
        <thead>
          <tr>
            <Box component="th" sx={{ ...headCellSx, textAlign: 'left' }}>
              <HelpLabel label="Entry and hold targets" help={explain(
                'Rows set the target price move for buying. Columns set the target for holding. Each cell shows the return for that pair.',
                'A cell showing +2% means $100 grew to $102 with those settings.')}>entry \ hold</HelpLabel>
            </Box>
            {holds.map((h) => (
              <Box component="th" key={h} sx={headCellSx}>
                {thr(h)}
              </Box>
            ))}
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e}>
              <Box component="th" sx={headCellSx}>{thr(e)}</Box>
              {holds.map((h) => {
                const value = lookup.get(`${e}|${h}`);
                const chosen = Boolean(best) && best.entry === e && best.hold === h;
                return (
                  <Tooltip key={h} title={`entry ${thr(e)}, hold ${thr(h)}: ${pct(value)}`} arrow>
                    <Box component="td" tabIndex={0} sx={heatCellSx(heatCell(value, SHARE_EDGES, scale), chosen)}>
                      {pct(value, 0)}
                      {chosen && <Box sx={{ fontSize: 10, fontWeight: 400 }}>selected</Box>}
                    </Box>
                  </Tooltip>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {showLegend && <HeatLegend edges={SHARE_EDGES} format={asPercent} suffix="of the largest value" />}
    </Box>
  );
}

export default ThresholdGrid;
