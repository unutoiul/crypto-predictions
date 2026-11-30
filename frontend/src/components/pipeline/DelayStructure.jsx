import { Alert, Chip, TableCell, TableRow, Typography } from '@mui/material';
import { SHARE_EDGES } from '../../theme/heat';
import { compact, num, pct } from '../../utils/format';
import DataTable from '../common/DataTable';
import HeatGrid from '../common/HeatGrid';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';

const known = (value) => value !== null && value !== undefined;
const asShare = (value) => `${Math.round(value * 100)}%`;
const lagLabel = (lag, unit) => {
  if (lag === 0) return `same ${unit}`;
  return `${Math.abs(lag)} ${unit === 'second' ? 's' : 'min'} ${lag > 0 ? 'later' : 'before'}`;
};
const pValue = (p) => (p < 0.001 ? '< 0.001' : num(p, 3));
const list = (names) => (names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0]);

const HELP = {
  trades: { meaning: 'How many trades the coin had on an average day of the period. The paper uses the number of trades as its measure of liquidity.',
    example: 'Bitcoin has millions a day; the coins the paper found to follow late have a few thousand.' },
  active: { meaning: 'The share of bars (minutes, or seconds on one-second bars) in which the coin traded at all. Without a trade its price cannot answer Bitcoin.',
    example: '40% means that in six minutes of ten nobody traded the coin.' },
  same: { meaning: 'How closely the coin’s minute moves go with Bitcoin’s move of the same minute, from 0 (not at all) to 1 (always together).',
    example: '0.80: the coin answers inside the same minute.' },
  later: { meaning: 'How closely the coin’s move goes with Bitcoin’s move of one minute earlier. Above zero, part of the answer comes a minute late.',
    example: '0.02 for a heavily traded coin, 0.15 or more for a late follower.' },
  lateShare: { meaning: 'Of all the following the coin shows within five minutes, the part that comes after the same minute.',
    example: '3%: it follows at once. 40%: much of its answer comes late.' },
  isi: { meaning: 'The paper’s immediate sensitivity indicator: the same-minute correlation minus the average of the five minutes after. High for a coin that answers at once.',
    example: '0.80 answers at once; near 0 or below, the answer is spread over the next minutes.' },
  passThrough: { meaning: 'How much of a Bitcoin minute move shows up in the coin’s next minute, once the coin’s own last minute is accounted for.',
    example: '5% means: after Bitcoin moves 0.10% in a minute, the coin moves a further 0.005% in the next.' },
  granger: { meaning: 'The paper’s Granger test with one lag: does Bitcoin’s last minute help to predict the coin’s next one? F is the test statistic.',
    example: 'With a million minutes even a tiny effect passes the test: read the pass-through beside it for its size.' },
  reverse: { meaning: 'The same test the other way round: does the coin’s last minute help to predict Bitcoin’s next one? The paper finds it does not.',
    example: '“No” for nearly every coin: the influence runs from Bitcoin to the coins.' },
};

/** What the tests say, in plain sentences. */
function reading(delay, coins) {
  const unit = delay.unit || 'minute';
  const late = delay.late || [];
  const rows = coins.map((coin) => delay.coins[coin]);
  const quiet = coins.filter((coin) => (delay.coins[coin].trades_per_day || 0) < 20000);
  const lines = [];
  lines.push(late.length
    ? `${late.length} of ${coins.length} coins follow${late.length === 1 ? 's' : ''} Bitcoin late: ${list(late)}. At least ${asShare(delay.late_share_min)} of ${late.length === 1 ? 'its' : 'their'} following comes after the same ${unit}, and Bitcoin’s last ${unit}${unit === 'second' ? 's help' : ' helps'} to predict ${late.length === 1 ? 'its' : 'their'} next one.`
    : `None of the ${coins.length} coins follows Bitcoin late: each makes its answer inside the same ${unit} (${asShare(Math.max(...rows.map((row) => row.late_share ?? 0)))} or less of it comes later).`);
  const test = delay.liquidity;
  if (test) {
    lines.push(test.supported
      ? `The less a coin is traded, the later it follows: across these ${test.n} coins the immediate response rises with the number of trades (correlation ${num(test.r, 2)}, p ${pValue(test.p)}). This is the paper’s second hypothesis.`
      : `Across these ${test.n} coins the immediate response does not clearly rise with the number of trades (correlation ${num(test.r, 2)}, p ${pValue(test.p)}). The paper found that it does across all 369 coins on Binance, most of all among the least traded.`);
  }
  if (!late.length && quiet.length === 0) {
    lines.push(`Every coin here trades more than 20,000 times a day. The paper found the delay in the least-traded coins, ranked 51st and below by number of trades; coins like these answer within the ${unit}. To see the delay, download some coins from the bottom of the liquidity ranking in Data Download and study them with these.`);
  }
  return lines;
}

/**
 * The paper's test of how late each coin follows Bitcoin, minute by minute: cross-correlation at
 * lags of five minutes either side, the immediate sensitivity indicator, a Granger test in both
 * directions, and whether the less-traded coins follow later.
 */
function DelayStructure({ study }) {
  const { delay } = study;
  if (!delay) {
    return (
      <SectionCard title="Which coins follow Bitcoin late">
        <Alert severity="info">
          This study was saved before the minute-by-minute delay tests were added. Run it again to see which coins
          answer Bitcoin in the same minute and which a minute or more later.
        </Alert>
      </SectionCard>
    );
  }
  const coins = study.settings.coins.filter((coin) => delay.coins[coin]);
  const at = delay.lags.indexOf(0);
  const unit = delay.unit || 'minute';
  const next = delay.lags.indexOf(1);
  const steps = delay.granger_lags || 1;
  return (
    <SectionCard title="Which coins follow Bitcoin late"
      subtitle={`Every ${unit} of the period, not only the impacts: how each coin’s moves go with ${study.settings.leader}’s move of the same ${unit}, of the ${unit}s before, and of the ${unit}s after. These are the tests of the paper this app follows (Kurihara and Matsumoto, 2026)${unit === 'second' ? ', run on seconds instead of minutes' : ''}.`}>
      <Alert severity={delay.late?.length ? 'success' : 'info'} sx={{ mb: 1 }}>
        {reading(delay, coins).map((line) => <Typography variant="body2" key={line}>{line}</Typography>)}
      </Alert>

      <SectionTitle title="When the coin answers"
        note={`How closely the coin’s move goes with ${study.settings.leader}’s, by how much later the coin’s move is taken. A coin that answers at once is dark under “same ${unit}” only; a late follower is also dark to the right of it.`} />
      <HeatGrid corner="coin \ its move, against Bitcoin’s"
        columns={delay.lags.map((lag) => lagLabel(lag, unit))}
        rows={coins.map((coin) => ({ key: coin, label: coin, values: delay.coins[coin].xcorr }))}
        format={(value) => num(Math.abs(value) < 0.005 ? 0 : value, 2)} edges={SHARE_EDGES}
        legend={{ format: asShare, suffix: 'of the largest correlation in the grid', negativeLabel: 'moves against' }} />

      <SectionTitle title="Coin by coin" note="The least-traded coins are at the top. “Follows late” needs both a late share of the answer and Bitcoin moves that help to predict the coin’s next one." />
      <DataTable columns={[{ label: 'Coin', align: 'left' }, { label: 'Trades a day', align: 'right', help: HELP.trades },
        { label: unit === 'second' ? 'Seconds with a trade' : 'Minutes with a trade', align: 'right', help: HELP.active },
        { label: `With Bitcoin, same ${unit}`, align: 'right', help: HELP.same },
        { label: `A ${unit} later`, align: 'right', help: HELP.later }, { label: 'Share that comes late', align: 'right', help: HELP.lateShare },
        { label: 'Immediate response (ISI)', align: 'right', help: HELP.isi },
        { label: steps > 1 ? `Bitcoin’s move in its next ${steps} ${unit}s` : `Bitcoin’s move in its next ${unit}`, align: 'right', help: HELP.passThrough },
        { label: 'Bitcoin predicts it', align: 'right', help: HELP.granger }, { label: 'It predicts Bitcoin', align: 'right', help: HELP.reverse },
        { label: 'Follows Bitcoin', align: 'left' }]} maxHeight={420}>
        {[...coins].sort((a, b) => (delay.coins[a].trades_per_day || 0) - (delay.coins[b].trades_per_day || 0)).map((coin) => {
          const row = delay.coins[coin];
          return (
            <TableRow key={coin} hover>
              <TableCell>{coin}</TableCell>
              <TableCell align="right">{compact(row.trades_per_day)}</TableCell>
              <TableCell align="right">{pct(row.active_share, 0, false)}</TableCell>
              <TableCell align="right">{num(row.xcorr[at], 2)}</TableCell>
              <TableCell align="right">{num(row.xcorr[next], 2)}</TableCell>
              <TableCell align="right">{pct(row.late_share, 0, false)}</TableCell>
              <TableCell align="right">{num(row.isi, 2)}</TableCell>
              <TableCell align="right">{known(row.pass_through) ? pct(row.pass_through, 1, false) : '–'}</TableCell>
              <TableCell align="right">
                {known(row.follows.f) ? `${row.follows.significant ? 'Yes' : 'No'} · F ${compact(row.follows.f)}` : '–'}
              </TableCell>
              <TableCell align="right">
                {known(row.leads.f) ? `${row.leads.significant ? 'Yes' : 'No'} · p ${pValue(row.leads.p)}` : '–'}
              </TableCell>
              <TableCell>
                {row.late
                  ? <Chip size="small" color="primary" label="Follows late" />
                  : <Chip size="small" variant="outlined" label="Answers at once" />}
              </TableCell>
            </TableRow>
          );
        })}
      </DataTable>
    </SectionCard>
  );
}

export default DelayStructure;
