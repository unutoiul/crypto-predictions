import { useState } from 'react';
import { Alert, Grid, TableCell, TableRow, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material';
import { intFmt, num, pct } from '../../utils/format';
import { TF_NAME, entryDelay, entryText, secondsToTime, times } from '../../utils/pipeline';
import DataTable from '../common/DataTable';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';
import { Delta } from '../common/values';

const RESPONSES = [
  { key: 'lagging', label: 'Lagged behind', note: 'moved clearly less than it usually does for such a Bitcoin move' },
  { key: 'in_step', label: 'Kept pace', note: 'moved about as much as it usually does' },
  { key: 'ahead', label: 'Overshot', note: 'moved clearly further than it usually does' },
  { key: 'opposite', label: 'Went the other way', note: 'moved against Bitcoin in the bar' },
];
const DIGITS = 3;      // these moves are hundredths of a percent: two decimals would show them all as zero
const known = (value) => value !== null && value !== undefined;
const share = (stats) => (stats.leader_same_bar ? stats.same_bar / stats.leader_same_bar : NaN);
const afterLabel = (seconds) => `${secondsToTime(seconds)} after`;
/** The seconds after the close at which the move was read; studies saved before one-second bars give minutes. */
const readAt = (fast) => fast.seconds || fast.minutes.map((minutes) => minutes * 60);
const HELP = {
  inBar: { meaning: 'How much of Bitcoin’s move the coins made inside the impact bar itself.',
    example: '1.2× means the coins moved 1.2% in a bar in which Bitcoin moved 1%.' },
  after: { meaning: 'How much further the coins went in Bitcoin’s direction after the impact bar closed, measured from the close itself.',
    example: '+0.005% after: a coin at $100 was half a cent further Bitcoin’s way by then.' },
  reliability: { meaning: 'How many times larger the first move after the close is than its own uncertainty, with all cases of a day counted as one.',
    example: 'At 1 it could be luck. From 3 it is hard to explain by chance.' },
};

/** One cell per minute read after the close; the columns never change order, so the position is the key. */
function MoveCells({ stats }) {
  return stats.moves.map((move, i) => <TableCell align="right" key={i}><Delta value={move} digits={DIGITS} /></TableCell>);
}

/** What the numbers say, in one paragraph, for the fastest bars of the study. */
function reading(study, tf, costBps) {
  const fast = study.timeframes[tf].fast;
  const { all, responses } = fast;
  const [first, behind] = [all.moves[0], responses.lagging.moves[0]];
  const last = all.moves[all.moves.length - 1];
  const delay = entryDelay(study.settings);
  const at = readAt(fast);
  const [firstAt, lastAt] = [secondsToTime(at[0]), secondsToTime(at[at.length - 1])];
  const cost = known(costBps) ? costBps / 1e4 : null;
  const largest = Math.max(...RESPONSES.map(({ key }) => Math.abs(responses[key].moves[0] ?? 0)), Math.abs(first ?? 0));
  const inBar = share(all);
  const lines = [
    `On ${TF_NAME[tf]} bars the coins had made ${times(inBar)} of Bitcoin’s move by the time the impact bar closed${inBar >= 0.9 ? ': the following happens inside the bar itself.' : ': part of their answer was still to come.'}`,
    `In the first ${firstAt} after the bar closed they went a further ${pct(first, DIGITS)} Bitcoin’s way; the coins that had lagged behind in the bar, ${pct(behind, DIGITS)}.`
      + ` ${lastAt} after the close the total was ${pct(last, DIGITS)}.`,
  ];
  if (cost) {
    lines.push(`A round trip costs about ${pct(cost, 2, false)}: ${largest > 0 ? `${Math.round(cost / largest)} times` : 'far more than'} the largest first move in the table below.`
      + ' That is why a pattern on fast bars can be real and still not pay.');
  }
  lines.push(delay === 0
    ? 'This study enters at the close of the bar, so all of this is inside its trades.'
    : `This study enters ${entryText(study.settings)}, so the move before that is not in its trades${at.includes(delay) ? `: the “${afterLabel(delay)}” column is what the entry gives away.` : '.'}`);
  return lines;
}

/**
 * How fast the coins follow Bitcoin: what they had done inside the impact bar, and how much they
 * added in the first minutes after it closed. Measured from the close itself, with no entry delay.
 */
function FollowSpeed({ study, costBps }) {
  const tfs = Object.keys(study.timeframes);
  const [choice, setChoice] = useState(tfs[0]);
  const tf = tfs.includes(choice) ? choice : tfs[0];
  if (!study.timeframes[tfs[0]].fast) {
    return (
      <SectionCard title="How fast the coins follow Bitcoin">
        <Alert severity="info">
          This study was saved before the first minutes after an impact were measured. Run it again to see how much
          of Bitcoin’s move each coin makes inside the bar and how much follows in the minutes after it.
        </Alert>
      </SectionCard>
    );
  }
  const minutes = readAt(study.timeframes[tfs[0]].fast);
  const info = study.timeframes[tf];
  const coins = study.settings.coins.filter((coin) => info.coins[coin]?.fast?.n)
    .sort((a, b) => (info.coins[b].fast.moves[0] ?? -1) - (info.coins[a].fast.moves[0] ?? -1));
  const afterColumns = minutes.map((m) => ({ label: afterLabel(m), align: 'right', help: HELP.after }));
  const reliabilityColumn = { label: `Reliability, first ${secondsToTime(minutes[0])}`, align: 'right', help: HELP.reliability };

  return (
    <SectionCard title="How fast the coins follow Bitcoin"
      subtitle="What the coins had done by the time the impact bar closed, and how much further they went in Bitcoin’s direction right after. Measured from the close of the bar itself, so no entry delay is in these numbers."
      actions={(
        <ToggleButtonGroup size="small" exclusive value={tf} onChange={(event, value) => value && setChoice(value)}
          aria-label="Bars shown in the two lower tables">
          {tfs.map((name) => <ToggleButton key={name} value={name} sx={{ minWidth: 52, textTransform: 'none' }}>{name}</ToggleButton>)}
        </ToggleButtonGroup>
      )}>
      <Alert severity="info" sx={{ mb: 1 }}>
        {reading(study, tfs[0], costBps).map((line) => <Typography variant="body2" key={line}>{line}</Typography>)}
      </Alert>

      <SectionTitle title="Every timeframe" note="All coins and all impacts together. A positive number is a move in the direction Bitcoin went." />
      <DataTable columns={[{ label: 'Bars', align: 'left' }, 'Bitcoin in the impact bar', { label: 'Coins in the same bar', align: 'right', help: HELP.inBar },
        ...afterColumns, reliabilityColumn]}>
        {tfs.map((name) => {
          const { all } = study.timeframes[name].fast;
          return (
            <TableRow key={name} hover selected={name === tf} onClick={() => setChoice(name)} sx={{ cursor: 'pointer' }}>
              <TableCell>{name}</TableCell>
              <TableCell align="right">{pct(all.leader_same_bar, 2, false)}</TableCell>
              <TableCell align="right">{pct(all.same_bar, 2, false)} · {times(share(all))}</TableCell>
              <MoveCells stats={all} />
              <TableCell align="right">{known(all.t_stats[0]) ? num(all.t_stats[0], 1) : '–'}</TableCell>
            </TableRow>
          );
        })}
      </DataTable>

      <Grid container spacing={3}>
        <Grid item xs={12}>
          <SectionTitle title={`${tf} bars: by what the coin did in the impact bar`}
            note="A coin that was behind when the bar closed catches up a little; one that overshot gives a little back." />
          <DataTable columns={[{ label: 'In the impact bar the coin', align: 'left' }, 'Cases', { label: 'Its move in the bar', align: 'right', help: HELP.inBar },
            ...afterColumns, reliabilityColumn]}>
            {RESPONSES.map(({ key, label, note }) => {
              const stats = info.fast.responses[key];
              return (
                <TableRow key={key} hover title={`The coin ${note}.`}>
                  <TableCell>{label}</TableCell>
                  <TableCell align="right">{intFmt(stats.n)} · {pct(stats.n / Math.max(1, info.fast.all.n), 0, false)}</TableCell>
                  <TableCell align="right">{known(stats.same_bar) ? `${pct(stats.same_bar, 2)} · ${times(share(stats))}` : '–'}</TableCell>
                  <MoveCells stats={stats} />
                  <TableCell align="right">{known(stats.t_stats[0]) ? num(stats.t_stats[0], 1) : '–'}</TableCell>
                </TableRow>
              );
            })}
          </DataTable>
        </Grid>
        <Grid item xs={12}>
          <SectionTitle title={`${tf} bars: coin by coin`} note="The coins that follow latest are at the top: they add the most after the bar has closed." />
          <DataTable columns={[{ label: 'Coin', align: 'left' }, { label: 'Its move in the bar', align: 'right', help: HELP.inBar }, ...afterColumns,
            reliabilityColumn]} maxHeight={380}>
            {coins.map((coin) => {
              const stats = info.coins[coin].fast;
              return (
                <TableRow key={coin} hover>
                  <TableCell>{coin}</TableCell>
                  <TableCell align="right">{pct(stats.same_bar, 2)} · {times(share(stats))}</TableCell>
                  <MoveCells stats={stats} />
                  <TableCell align="right">{known(stats.t_stats[0]) ? num(stats.t_stats[0], 1) : '–'}</TableCell>
                </TableRow>
              );
            })}
          </DataTable>
        </Grid>
      </Grid>
    </SectionCard>
  );
}

export default FollowSpeed;
