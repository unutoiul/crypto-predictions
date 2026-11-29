import { useEffect, useRef } from 'react';
import { Alert, Box, LinearProgress, Paper, Tooltip, Typography } from '@mui/material';
import {
  INK2,
  SHARE_EDGES,
  XCORR_EDGES,
  heatCell,
  heatLegendSteps,
  pct,
  signColor,
  thr,
} from './format';

/** Signed percentage in the theme's up / down colour. */
export function Delta({ value, digits = 1 }) {
  return (
    <Box component="span" sx={{ color: signColor(value), fontVariantNumeric: 'tabular-nums' }}>
      {pct(value, digits)}
    </Box>
  );
}

/** One headline number. */
export function StatTile({ label, value, note, color }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.5, height: '100%' }}>
      <Typography variant="caption" color="text.secondary" component="div">
        {label}
      </Typography>
      <Typography sx={{ fontSize: 22, fontWeight: 600, lineHeight: 1.3, color: color || 'text.primary' }}>
        {value}
      </Typography>
      {note && (
        <Typography variant="caption" color="text.secondary" component="div">
          {note}
        </Typography>
      )}
    </Paper>
  );
}

/** Progress bar, current step and log of a background job. */
export function JobProgress({ job, title }) {
  const logRef = useRef(null);
  const lineCount = job?.logs?.length || 0;
  useEffect(() => {
    // keep the newest log line in view while the job runs
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [lineCount]);

  if (!job) return null;
  const running = job.status === 'queued' || job.status === 'running';
  const lines = job.logs || [];
  return (
    <Box sx={{ mt: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 0.5 }}>
        <Typography variant="subtitle2" sx={{ flexShrink: 0 }}>
          {title || job.title}
        </Typography>
        <Box sx={{ flexGrow: 1 }}>
          <LinearProgress
            variant={job.status === 'queued' ? 'indeterminate' : 'determinate'}
            value={job.progress || 0}
            color={job.status === 'failed' ? 'error' : 'primary'}
            sx={{ height: 8, borderRadius: 4 }}
          />
        </Box>
        <Typography variant="body2" color="text.secondary" sx={{ minWidth: 44, textAlign: 'right' }}>
          {Math.round(job.progress || 0)}%
        </Typography>
      </Box>
      {running && (
        <Typography variant="caption" color="text.secondary">
          {job.status === 'queued' ? 'Waiting for a free worker…' : [job.phase, job.detail].filter(Boolean).join(': ')}
        </Typography>
      )}
      {job.status === 'failed' && (
        <Alert severity="error" sx={{ mt: 1 }}>
          {job.error || 'The job failed.'}
        </Alert>
      )}
      {lines.length > 0 && (
        <Paper
          ref={logRef}
          variant="outlined"
          sx={{ mt: 1, p: 1, maxHeight: 180, overflow: 'auto', bgcolor: 'background.default', fontFamily: 'monospace' }}
        >
          {lines.slice(-200).map((line, index) => (
            <Typography key={index} component="div" sx={{ fontSize: 12, fontFamily: 'inherit', color: 'text.primary' }}>
              <Box component="span" sx={{ color: INK2 }}>
                {line.time}
              </Box>{' '}
              {line.message}
            </Typography>
          ))}
        </Paper>
      )}
    </Box>
  );
}

const cellBase = {
  padding: '7px 10px',
  textAlign: 'right',
  borderRadius: 3,
  fontSize: 13,
  fontVariantNumeric: 'tabular-nums',
  minWidth: 62,
};
const headCell = { padding: '4px 8px', fontSize: 12, fontWeight: 500, color: INK2, textAlign: 'right' };

function HeatLegend({ edges, suffix }) {
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1, mt: 1 }}>
      {heatLegendSteps(edges).map((step) => (
        <Box key={step.label} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
          <Box sx={{ width: 14, height: 14, borderRadius: '2px', bgcolor: step.background }} />
          <Typography variant="caption" color="text.secondary">
            {step.label}
          </Typography>
        </Box>
      ))}
      {suffix && (
        <Typography variant="caption" color="text.secondary">
          {suffix}
        </Typography>
      )}
    </Box>
  );
}

/** Cross-correlation of each coin with the leader at lags -5 .. +5 (rows: coins, columns: lags). */
export function XcorrTable({ stats }) {
  const lags = stats.lags || [];
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <table style={{ borderCollapse: 'separate', borderSpacing: 2 }}>
        <thead>
          <tr>
            <th style={{ ...headCell, textAlign: 'left' }}>Lag (minutes)</th>
            {lags.map((lag) => (
              <th key={lag} style={headCell}>
                {lag > 0 ? `+${lag}` : lag}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {stats.symbols.map((symbol) => (
            <tr key={symbol}>
              <th style={{ ...headCell, textAlign: 'left', color: '#191919', fontWeight: 600 }}>{symbol}</th>
              {stats.xcorr[symbol].map((value, i) => (
                <Tooltip
                  key={lags[i]}
                  title={`${symbol}, lag ${lags[i]}: correlation ${value.toFixed(3)}${
                    lags[i] < 0 ? ` (${stats.leader} moved ${-lags[i]} min earlier)` : ''
                  }`}
                  arrow
                >
                  <td
                    style={{
                      ...cellBase,
                      ...heatCell(value, XCORR_EDGES),
                      outline: lags[i] === stats.peak_lag[symbol] ? '2px solid #191919' : 'none',
                      outlineOffset: -2,
                      fontWeight: lags[i] === stats.peak_lag[symbol] ? 600 : 400,
                    }}
                    tabIndex={0}
                  >
                    {value.toFixed(3)}
                  </td>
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

/** Entry x hold threshold grid coloured by its share of the largest absolute value. */
export function ThresholdGrid({ table, best, valueKey = 'mean_return', showLegend = true }) {
  const entries = [...new Set(table.map((r) => r.entry))].sort((a, b) => a - b);
  const holds = [...new Set(table.map((r) => r.hold))].sort((a, b) => a - b);
  const lookup = new Map(table.map((r) => [`${r.entry}|${r.hold}`, r[valueKey]]));
  const scale = Math.max(0, ...table.map((r) => Math.abs(r[valueKey] ?? 0)));
  return (
    <Box sx={{ overflowX: 'auto' }}>
      <table style={{ borderCollapse: 'separate', borderSpacing: 2 }}>
        <thead>
          <tr>
            <th style={{ ...headCell, textAlign: 'left' }}>entry \ hold</th>
            {holds.map((h) => (
              <th key={h} style={headCell}>
                {thr(h)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e}>
              <th style={headCell}>{thr(e)}</th>
              {holds.map((h) => {
                const value = lookup.get(`${e}|${h}`);
                const chosen = best && best.entry === e && best.hold === h;
                return (
                  <Tooltip key={h} title={`entry ${thr(e)}, hold ${thr(h)}: ${pct(value)}`} arrow>
                    <td
                      style={{
                        ...cellBase,
                        ...heatCell(value, SHARE_EDGES, scale),
                        outline: chosen ? '2px solid #191919' : 'none',
                        outlineOffset: -2,
                        fontWeight: chosen ? 600 : 400,
                      }}
                      tabIndex={0}
                    >
                      {pct(value, 0)}
                      {chosen && <div style={{ fontSize: 10, fontWeight: 400 }}>selected</div>}
                    </td>
                  </Tooltip>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {showLegend && (
        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1, mt: 1 }}>
          {heatLegendSteps(SHARE_EDGES.map((e) => `${Math.round(e * 100)}%`)).map((step) => (
            <Box key={step.label} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
              <Box sx={{ width: 14, height: 14, borderRadius: '2px', bgcolor: step.background }} />
              <Typography variant="caption" color="text.secondary">
                {step.label}
              </Typography>
            </Box>
          ))}
          <Typography variant="caption" color="text.secondary">
            of the largest value
          </Typography>
        </Box>
      )}
    </Box>
  );
}

/** Colour key shown next to a coin name in tables. */
export function Swatch({ color }) {
  return (
    <Box
      component="span"
      sx={{ display: 'inline-block', width: 14, height: 3, borderRadius: 1, bgcolor: color, mr: 1, verticalAlign: 'middle' }}
    />
  );
}
