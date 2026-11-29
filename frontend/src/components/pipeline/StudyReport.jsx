import { useState } from 'react';
import { Alert, Box, Button, Chip, Grid, TableCell, TableRow, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import { CHART_COLORS, VALUE_FORMATS, groupedBarOptions, xyOptions } from '../../theme/charts';
import { SHARE_EDGES } from '../../theme/heat';
import { intFmt, num, pct } from '../../utils/format';
import { TF_NAME, barsToTime, entryText, times } from '../../utils/pipeline';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import HeatGrid from '../common/HeatGrid';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { Delta, TileRow } from '../common/values';
import DelayStructure from './DelayStructure';
import FollowSpeed from './FollowSpeed';

const SIDES = [{ key: 'up', label: 'After a Bitcoin jump', sign: 1 }, { key: 'down', label: 'After a Bitcoin drop', sign: -1 }];
const asShare = (value) => `${Math.round(value * 100)}%`;
const known = (value) => value !== null && value !== undefined;
const left = (label) => ({ label, align: 'left' });

/** What the coin's price did: the study measures moves in Bitcoin's direction, a reader thinks in up and down. */
const priceMove = (stats, sign, index) => (known(stats?.moves[index]) ? sign * stats.moves[index] : null);

function Overview({ study }) {
  const tfs = Object.keys(study.timeframes);
  const first = study.timeframes[tfs[0]];
  const ref = first.horizons.indexOf(first.ref_horizon);
  const rows = (side) => [
    { key: 'all', label: 'All coins', values: tfs.map((tf) => priceMove(study.timeframes[tf].all[side.key], side.sign, ref)) },
    ...study.settings.coins.map((coin) => ({
      key: coin, label: coin, values: tfs.map((tf) => priceMove(study.timeframes[tf].coins[coin]?.[side.key], side.sign, ref)),
    })),
  ];
  return (
    <Grid container spacing={3}>
      {SIDES.map((side) => (
        <Grid item xs={12} lg={6} key={side.key}>
          <SectionTitle title={side.label}
            note={`Average move of each coin over the ${first.ref_horizon} bars after the entry, ${entryText(study.settings.delay_minutes)}.`} />
          <HeatGrid corner="coin \ bars"
            columns={tfs.map((tf) => `${tf} · next ${barsToTime(tf, first.ref_horizon)}`)}
            rows={rows(side)} format={(value) => pct(value, 2)} edges={SHARE_EDGES}
            legend={{ format: asShare, suffix: 'of the largest move in the grid', negativeLabel: 'a fall' }} />
        </Grid>
      ))}
    </Grid>
  );
}

function TimeframeDetail({ study, tf }) {
  const info = study.timeframes[tf];
  const ref = info.horizons.indexOf(info.ref_horizon);
  const coins = study.settings.coins.filter((coin) => info.coins[coin]);
  const capture = SIDES.map((side) => info.all[side.key].capture).filter(known);
  const path = (side) => [[0, 0], ...info.horizons.map((bars, i) => [bars, priceMove(info.all[side.key], side.sign, i)])]
    .filter((point) => known(point[1])).map(([x, y]) => [x, y * 100]);
  return (
    <>
      <TileRow tiles={[
        { label: 'Impacts found', value: intFmt(info.impacts.up + info.impacts.down),
          note: `${intFmt(info.impacts.up)} jumps, ${intFmt(info.impacts.down)} drops · ${num(info.impacts.per_day, 1)} a day` },
        { label: 'Bitcoin’s usual bar move', value: pct(info.leader_typical_move, 2, false), note: `a typical ${TF_NAME[tf]} bar` },
        { label: 'Bitcoin’s move in an impact', value: pct(info.leader_impact_move, 2, false), note: 'typical size, up or down' },
        { label: 'Coins in the same bar', value: capture.length ? times(capture.reduce((a, b) => a + b, 0) / capture.length) : '–',
          note: 'of Bitcoin’s move, on average' },
        { label: 'Cases', value: intFmt(info.events), note: 'one per coin and impact' },
      ]} />
      <Grid container spacing={3}>
        <Grid item xs={12} lg={5}>
          <SectionTitle title="What followed, all coins"
            note={`Average move from the entry (${entryText(study.settings.delay_minutes)}), by bars held. One bar is ${barsToTime(tf, 1)}.`} />
          <Chart options={xyOptions({
            series: SIDES.map((side, i) => ({
              name: side.label, color: i === 0 ? CHART_COLORS.accent : CHART_COLORS.alternate, points: path(side), markers: true,
            })),
            x: { title: 'Bars after the entry', tick: 6, min: 0 },
            y: { title: 'Average move', suffix: '%', format: VALUE_FORMATS.signedPercent2, mark: { value: 0 } },
          })} />
        </Grid>
        <Grid item xs={12} lg={7}>
          <SectionTitle title={`The same, coin by coin, ${info.ref_horizon} bars on`}
            note={`Average move over the next ${barsToTime(tf, info.ref_horizon)}. A coin that keeps going after a jump has a bar to the right in the first series.`} />
          <Chart options={groupedBarOptions({
            categories: coins,
            series: SIDES.map((side, i) => ({
              name: side.label, color: i === 0 ? CHART_COLORS.accent : CHART_COLORS.alternate,
              values: coins.map((coin) => {
                const value = priceMove(info.coins[coin][side.key], side.sign, ref);
                return known(value) ? value * 100 : null;
              }),
            })),
            format: VALUE_FORMATS.signedPercent2,
          })} />
        </Grid>
      </Grid>
      <SectionTitle title="Coin by coin"
        note="“Went Bitcoin’s way” is how often the coin had moved in the direction of the impact by then. Reliability counts the cases of one day as one observation; from about 3 a number is hard to explain by chance." />
      <DataTable columns={[left('Coin'), 'Moves with Bitcoin', 'Same-bar response', 'After a jump', 'Jump: went Bitcoin’s way',
        'Jump: reliability', 'After a drop', 'Drop: went Bitcoin’s way', 'Drop: reliability', 'Cases']} maxHeight={420}>
        {coins.map((coin) => {
          const row = info.coins[coin];
          return (
            <TableRow key={coin} hover>
              <TableCell>{coin}</TableCell>
              <TableCell align="right">{num(row.corr, 2)}</TableCell>
              <TableCell align="right">{times(known(row.up.capture) && known(row.down.capture) ? (row.up.capture + row.down.capture) / 2 : NaN)}</TableCell>
              {SIDES.map((side) => [
                <TableCell align="right" key={`${side.key}-move`}><Delta value={priceMove(row[side.key], side.sign, ref)} digits={2} /></TableCell>,
                <TableCell align="right" key={`${side.key}-rate`}>{pct(row[side.key].follow_rates[ref], 0, false)}</TableCell>,
                // the study measures in Bitcoin's direction; the sign shown here follows the price move beside it
                <TableCell align="right" key={`${side.key}-t`}>
                  {known(row[side.key].t_stats[ref]) ? num(side.sign * row[side.key].t_stats[ref], 1) : '–'}
                </TableCell>,
              ])}
              <TableCell align="right">{intFmt(row.up.n + row.down.n)}</TableCell>
            </TableRow>
          );
        })}
      </DataTable>
    </>
  );
}

/** A saved study: where coins went after Bitcoin impacts, over the whole period at once. */
function StudyReport({ study, onTrain, costBps }) {
  const tfs = Object.keys(study.timeframes);
  const [tf, setTf] = useState(tfs[0]);
  const shown = tfs.includes(tf) ? tf : tfs[0];
  const { settings, summary, findings } = study;
  const clear = findings.filter((item) => item.strength === 'clear');
  return (
    <>
      <SectionCard
        title="What the study found"
        subtitle={`${settings.coins.length} coins against ${settings.leader}, ${settings.start} to ${summary.end}. An impact is a ${settings.leader} bar of at least ${settings.threshold} times its usual move; a trade is entered ${entryText(settings.delay_minutes)}.`}
        actions={onTrain && (
          <Button variant="contained" endIcon={<ArrowForwardIcon />} onClick={onTrain} sx={{ textTransform: 'none' }}>
            Train on this study
          </Button>
        )}
      >
        <Alert severity={clear.length ? 'info' : 'warning'} sx={{ mb: 2 }}>
          <Typography variant="subtitle2">{summary.headline}</Typography>
          <Typography variant="body2">
            This looks back at the whole period at once, so it shows where to look, not what to trade. Whether any of
            it holds on months that were not looked at, after costs, is what training tests.
          </Typography>
        </Alert>
        <TileRow tiles={[
          { label: 'Coins studied', value: settings.coins.length, note: `against ${settings.leader}` },
          { label: 'Period', value: `${Math.round((study.data.end_ms - study.data.start_ms) / 86400000)} days`, note: `${settings.start} → ${summary.end}` },
          { label: 'Impacts', value: intFmt(summary.impacts), note: `on ${tfs.join(', ')} bars` },
          { label: 'Cases', value: intFmt(summary.cases), note: 'coin-and-impact pairs' },
        ]} />
        <Overview study={study} />
        {findings.length > 0 && (
          <>
            <SectionTitle title="Clearest readings"
              note={`About ${tfs.length * settings.coins.length * 2} coin, timeframe and direction combinations are compared, so around ${Math.round(tfs.length * settings.coins.length * 2 * 0.05)} “hints” this size are expected from chance alone.`} />
            {findings.map((item) => (
              <Box key={`${item.timeframe}-${item.coin}-${item.impact}`} sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, py: 0.5 }}>
                <Chip size="small" label={item.strength === 'clear' ? 'Clear' : 'Hint'} color={item.strength === 'clear' ? 'primary' : 'default'}
                  variant={item.strength === 'clear' ? 'filled' : 'outlined'} sx={{ minWidth: 58, mt: 0.25 }} />
                <Typography variant="body2">{item.text}</Typography>
              </Box>
            ))}
          </>
        )}
      </SectionCard>

      <DelayStructure study={study} />
      <FollowSpeed study={study} costBps={costBps} />

      <SectionCard
        title="One timeframe in detail"
        actions={(
          <ToggleButtonGroup size="small" exclusive value={shown} onChange={(event, value) => value && setTf(value)} aria-label="Timeframe">
            {tfs.map((value) => (
              <ToggleButton key={value} value={value} sx={{ minWidth: 56, textTransform: 'none' }}>{value}</ToggleButton>
            ))}
          </ToggleButtonGroup>
        )}
      >
        <TimeframeDetail study={study} tf={shown} />
      </SectionCard>
    </>
  );
}

export default StudyReport;
