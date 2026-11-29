import { useMemo, useState } from 'react';
import { Autocomplete, Box, TextField, Typography } from '@mui/material';
import { CHART_COLORS, xyOptions } from '../../theme/charts';
import { intFmt, num } from '../../utils/format';
import Chart from '../common/Chart';
import SectionTitle from '../common/SectionTitle';

const LEADER_COLOR = [CHART_COLORS.accent, CHART_COLORS.alternate];

/** Largest delayed answer of a coin across the chosen leaders: what the list is ordered by. */
const lateness = (row, leaders) => Math.max(...leaders.map((leader) => row.lag?.leaders[leader]?.later ?? -Infinity));

/**
 * One coin's answer to each leader, minute by minute: the correlation of the coin's return with
 * the leader's return 0, 1, ... 15 minutes earlier. A coin that follows late has its bump to the right.
 */
function LagProfile({ rows, leaders, scan }) {
  const measured = useMemo(
    () => rows.filter((row) => row.lag && leaders.some((leader) => row.lag.leaders[leader]?.profile))
      .sort((a, b) => lateness(b, leaders) - lateness(a, leaders)),
    [rows, leaders]
  );
  const [choice, setChoice] = useState(null);
  const shown = measured.find((row) => row.symbol === choice) || measured[0];
  if (!scan?.max_lag || !shown || leaders.length === 0) return null;

  const floor = scan.noise_floor;
  const span = [0, scan.max_lag];
  const series = [
    { name: `Noise band (±${num(floor)})`, kind: 'reference', points: [[span[0], floor], [span[1], floor]] },
    { kind: 'reference', points: [[span[0], -floor], [span[1], -floor]] },
    ...leaders.map((leader, i) => ({
      name: `${shown.symbol} vs ${leader}`, color: LEADER_COLOR[i] || CHART_COLORS.context, markers: true,
      points: (shown.lag.leaders[leader]?.profile || []).map((value, minute) => [minute, value]),
    })),
  ];
  const reads = leaders.map((leader) => [leader, shown.lag.leaders[leader]]).filter(([, read]) => read);

  return (
    <Box sx={{ mt: 3 }}>
      <SectionTitle title="Reaction minute by minute"
        note={`How strongly a coin's one-minute return moved with the leader's return 0 to ${scan.max_lag} minutes earlier, over the last ${intFmt(scan.bars)} minutes. A coin that answers late has its peak to the right of 0. The list starts with the coins whose answer comes latest.`} />
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2, mb: 1 }}>
        <Autocomplete size="small" sx={{ width: 220 }} options={measured.map((row) => row.symbol)} value={shown.symbol}
          disableClearable onChange={(event, value) => setChoice(value)}
          renderInput={(params) => <TextField {...params} label="Coin" />} />
        <Typography variant="body2" color="text.secondary">
          {reads.map(([leader, read]) => `vs ${leader}: same minute ${num(read.lag0)}, strongest later answer +${read.peak_lag} min (${num(read.peak)}), minutes 2 to ${scan.max_lag} together ${num(read.later)}`).join(' · ')}
        </Typography>
      </Box>
      <Chart options={xyOptions({
        series,
        x: { title: 'Minutes after the leader moved', tick: 1, min: 0, max: scan.max_lag },
        y: { title: 'Correlation', format: (v) => num(v), mark: { value: 0 } },
        height: 300,
      })} />
    </Box>
  );
}

export default LagProfile;
