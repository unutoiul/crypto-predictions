import { Box, Typography } from '@mui/material';
import { useTheme } from '@mui/material/styles';

/** Response of one coin to a one-standard-deviation leader shock, with its bootstrap band. */
function ImpulseChart({ symbol, horizon, response, lower, upper }) {
  const { palette } = useTheme();
  const color = palette.chart.accent;
  const width = 260;
  const height = 150;
  const pad = { left: 38, right: 8, top: 10, bottom: 22 };
  const toBps = (v) => v * 1e4;
  const values = [...response, ...lower, ...upper].map(toBps);
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  const span = hi - lo || 1;
  const x = (i) => pad.left + ((width - pad.left - pad.right) * i) / (horizon.length - 1);
  const y = (v) => pad.top + (height - pad.top - pad.bottom) * (1 - (toBps(v) - lo) / span);
  const line = response.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const band = [
    ...upper.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`),
    ...lower.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).reverse(),
  ].join(' ');
  return (
    <Box>
      <Typography variant="subtitle2">{symbol}</Typography>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label={`Impulse response of ${symbol}`}>
        {[lo, hi].map((v) => (
          <text key={v} x={pad.left - 6} y={pad.top + (height - pad.top - pad.bottom) * (1 - (v - lo) / span) + 4}
            textAnchor="end" fontSize="10" fill={palette.text.secondary}>
            {(Math.abs(v) < 0.05 ? 0 : v).toFixed(1)}
          </text>
        ))}
        <line x1={pad.left} x2={width - pad.right} y1={pad.top} y2={pad.top} stroke={palette.divider} />
        <line x1={pad.left} x2={width - pad.right} y1={y(0)} y2={y(0)} stroke={palette.chart.axis} />
        <polygon points={band} fill={color} opacity="0.12" />
        <polyline points={line} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        {response.map((v, i) => (
          <g key={horizon[i]}>
            <circle cx={x(i)} cy={y(v)} r="3.5" fill={color} stroke={palette.background.paper} strokeWidth="1.5" />
            <circle cx={x(i)} cy={y(v)} r="12" fill="transparent">
              <title>
                {`${horizon[i]} min after the shock: ${toBps(v).toFixed(2)} bps (95% band ${toBps(lower[i]).toFixed(2)} to ${toBps(upper[i]).toFixed(2)})`}
              </title>
            </circle>
          </g>
        ))}
        {[0, Math.floor((horizon.length - 1) / 2), horizon.length - 1].map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor="middle" fontSize="10" fill={palette.text.secondary}>
            {horizon[i]}
          </text>
        ))}
      </svg>
    </Box>
  );
}

export default ImpulseChart;
