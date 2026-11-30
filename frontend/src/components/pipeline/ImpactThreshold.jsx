import { useEffect, useState } from 'react';
import { Alert, Box, Chip, InputAdornment, Slider, TableCell, TableRow, TextField, Typography } from '@mui/material';
import api from '../../services/api';
import { intFmt, num, pct } from '../../utils/format';
import { times } from '../../utils/pipeline';
import { explain } from '../../utils/termHelp';
import DataTable from '../common/DataTable';

const MIN = 1;            // the range a study accepts
const MAX = 10;
const MARKS = [1, 2, 3, 4, 5, 6, 8, 10].map((value) => ({ value, label: `${value}×` }));
const tenth = (value) => Math.round(value * 10) / 10;
const perDay = (value) => num(value, value >= 10 ? 0 : value >= 1 ? 1 : 2);

const VERDICTS = {
  ok: { label: 'Enough', color: 'success' },
  rare: { label: 'Too rare for an edge', color: 'warning' },
  few: { label: 'Too few to train', color: 'warning' },
  short: { label: 'Period too short', color: 'default' },
  many: { label: 'Too many: raise the number', color: 'warning' },
};
// cases of one timeframe a run can hold in memory with room to spare: every case carries its inputs
const MAX_CASES = 3000000;

const COLUMNS = [
  { label: 'Bars', align: 'left' },
  { label: 'Smallest impact', align: 'right', help: explain(
    'The Bitcoin move that just counts as an impact on these bars: the chosen number of times its usual move over the period.',
    'If Bitcoin usually moves 0.09% in five minutes, 2.5× starts at about 0.22%.') },
  { label: 'Impacts', align: 'right', help: explain(
    'Bars of the period in which Bitcoin moved at least that much, up or down.',
    '14,000 impacts in two years of 5-minute bars is about one bar in fifteen.') },
  { label: 'A day', align: 'right', help: explain(
    'How often an impact comes on average. The Live Dashboard can only show a signal on an impact, so this is also how often it can speak.',
    'At 2 a day, these bars give a couple of chances a day.') },
  { label: 'Cases', align: 'right', help: explain(
    'One coin at one impact. Cases are what Training sorts into patterns and learns from.',
    '1,000 impacts with 13 coins ticked give about 13,000 cases.') },
  { label: 'Tested on unseen months', align: 'right', help: explain(
    'The cases Training can test: those after the first days that only train, in months that had enough earlier cases to train a model.',
    '150,000 on 600 days means its results rest on that many cases, spread over 600 different days.') },
  { label: 'For the next steps', align: 'left', help: explain(
    'Whether Training and Backtest get enough from these bars at this threshold.',
    'Too few to train: Training would stop with an error. Too rare for an edge: it runs, but no pattern can pass the test.') },
];

/** What the next steps make of one timeframe at the threshold with index `at` of the grid. */
function verdictOf(info, at, rules) {
  if (info.too_short) return 'short';
  if (info.impacts[at] * (info.coins || 1) > MAX_CASES) return 'many';
  if (info.scored_cases[at] < rules.min_train_cases) return 'few';
  if (info.scored_days[at] < rules.min_days) return 'rare';
  return 'ok';
}

/** One sentence per timeframe that will not carry through the chain. */
function warnings(preview, shown, at) {
  const { rules } = preview;
  const of = (key) => shown.filter((tf) => verdictOf({ ...preview.timeframes[tf], coins: preview.coins }, at, rules) === key);
  const out = [];
  if (of('short').length) {
    out.push(`The study leaves out ${of('short').join(', ')}: the period has fewer than the ${intFmt(preview.timeframes[of('short')[0]].bars_needed)} bars it needs.`);
  }
  if (preview.test_months === 0) {
    out.push(`The period is shorter than the ${preview.min_train_days} days Training only learns from, so it has no month left to test.`);
  } else if (of('few').length) {
    out.push(`Training would stop with an error: ${of('few').map((tf) => `${tf} has ${intFmt(preview.timeframes[tf].scored_cases[at])}`).join(', ')} cases in the months it can test, and it needs ${intFmt(rules.min_train_cases)} on every timeframe.`);
  }
  if (of('many').length) {
    out.push(`On ${of('many').join(', ')} bars this number gives more than ${intFmt(MAX_CASES)} cases: the study and the training would need several gigabytes of memory and many minutes. On one-second bars a small move is common, so an impact has to be larger: raise the number until the table says “Enough”.`);
  }
  const rare = of('rare');
  if (rare.length) {
    const days = rare.map((tf) => `${preview.timeframes[tf].scored_days[at]}${rare.length > 1 ? ` (${tf})` : ''}`).join(' and ');
    out.push(`Nothing on ${rare.join(', ')} bars can become a tested edge: a pattern needs trades on ${rules.min_days} different days, and the impacts of the test months fall on only ${days}.`);
  }
  return out;
}

/**
 * How large a Bitcoin move counts as an impact: any multiple of its usual move, in tenths.
 * Under the control, what that choice gives on the stored Bitcoin bars of the chosen period,
 * timeframe by timeframe, and whether Training and Backtest can work with it. `coins` are the
 * ticked coins (without the leader); nothing is counted while `ready` is false.
 */
function ImpactThreshold({ value, onChange, leader, coins, start, end, timeframes, ready }) {
  const [text, setText] = useState(String(value));
  const [preview, setPreview] = useState(null);
  const [failed, setFailed] = useState('');
  const asked = ready && coins.length && timeframes.length ? [coins.join(','), start, end, timeframes.join(',')].join('|') : '';

  useEffect(() => {
    if (Number(text) !== value) setText(String(value));
  }, [value]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!asked) {
      setPreview(null);
      setFailed('');
      return undefined;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {       // wait for the ticking and typing to stop
      try {
        const data = await api.pipelineImpacts(coins, start, end, timeframes);
        if (!cancelled) {
          setPreview({ ...data, asked });
          setFailed('');
        }
      } catch (e) {
        if (!cancelled) {
          setPreview(null);
          setFailed(e.message);
        }
      }
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [asked]);   // eslint-disable-line react-hooks/exhaustive-deps

  const typed = (raw) => {
    setText(raw);
    const number = Number(raw);
    if (raw !== '' && number >= MIN && number <= MAX) onChange(tenth(number));
  };
  const outOfRange = !(Number(text) >= MIN && Number(text) <= MAX);

  const shown = preview ? timeframes.filter((tf) => preview.timeframes[tf]) : [];
  const at = preview ? Math.min(preview.grid.length - 1, Math.max(0, Math.round((value - preview.grid[0]) * 10))) : 0;
  const notes = preview ? warnings(preview, shown, at) : [];

  return (
    <Box sx={{ mb: 2 }}>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', columnGap: 3, rowGap: 1 }}>
        <TextField size="small" type="number" label="A Bitcoin bar is an impact from" value={text} error={outOfRange}
          onChange={(e) => typed(e.target.value)} onBlur={() => setText(String(value))} sx={{ width: 230 }}
          inputProps={{ min: MIN, max: MAX, step: 0.1 }} helperText={`Any number from ${MIN} to ${MAX}`}
          InputProps={{ endAdornment: <InputAdornment position="end">× its usual move</InputAdornment> }} />
        <Slider value={value} min={MIN} max={MAX} step={0.1} marks={MARKS} onChange={(e, next) => onChange(tenth(next))}
          valueLabelDisplay="auto" valueLabelFormat={(v) => `${v}×`} aria-label="Impact threshold"
          sx={{ flex: '1 1 280px', maxWidth: 560, mt: 0.5 }} />
      </Box>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 1, mb: 1.5 }}>
        {times(value)} means {leader} moved at least {value} times its usual amount for a bar of that length. The usual
        amount is measured on the bars just before, so it follows the market: a calm week needs a smaller move than a
        wild one. A higher number gives fewer, larger impacts. The study fixes this number, and Training, Backtest and
        the Live Dashboard all use the same one.
      </Typography>

      {failed && (
        <Alert severity="info" sx={{ mb: 1.5 }}>
          The impacts could not be counted for this choice ({failed}). The study can still be run.
        </Alert>
      )}
      {preview && shown.length > 0 && (
        <Box sx={{ opacity: preview.asked === asked ? 1 : 0.5, transition: 'opacity 0.2s' }}>
          <DataTable columns={COLUMNS}>
            {shown.map((tf) => {
              const info = preview.timeframes[tf];
              const verdict = VERDICTS[verdictOf({ ...info, coins: preview.coins }, at, preview.rules)];
              const chip = <Chip size="small" label={verdict.label} color={verdict.color} variant={verdict.color === 'success' ? 'outlined' : 'filled'} />;
              if (info.too_short) {
                return (
                  <TableRow key={tf}>
                    <TableCell sx={{ fontWeight: 600 }}>{tf}</TableCell>
                    <TableCell colSpan={5} sx={{ color: 'text.secondary' }}>
                      {intFmt(info.bars)} bars in the period; the study needs {intFmt(info.bars_needed)}
                    </TableCell>
                    <TableCell>{chip}</TableCell>
                  </TableRow>
                );
              }
              const impacts = info.impacts[at];
              return (
                <TableRow key={tf}>
                  <TableCell sx={{ fontWeight: 600 }}>{tf}</TableCell>
                  <TableCell align="right">about ±{pct(value * info.typical_move, 2, false)}</TableCell>
                  <TableCell align="right">{intFmt(impacts)}</TableCell>
                  <TableCell align="right">{perDay(impacts / info.days)}</TableCell>
                  <TableCell align="right">{intFmt(impacts * preview.coins)}</TableCell>
                  <TableCell align="right">
                    {intFmt(info.scored_cases[at])} on {intFmt(info.scored_days[at])} days
                  </TableCell>
                  <TableCell>{chip}</TableCell>
                </TableRow>
              );
            })}
          </DataTable>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.75 }}>
            Counted on {preview.leader}&apos;s stored bars from {preview.start} to {preview.end}, with {preview.coins}{' '}
            coin{preview.coins === 1 ? '' : 's'} ticked. Training learns on the first {preview.min_train_days} days
            and tests the {preview.test_months} {(preview.test_days || 30) < 28 ? 'week' : 'month'}{preview.test_months === 1 ? '' : 's'} after them. The study gives
            the exact numbers.
          </Typography>
          {notes.length > 0 && (
            <Alert severity="warning" sx={{ mt: 1.5 }}>
              {notes.map((note) => <Typography variant="body2" key={note}>{note}</Typography>)}
              <Typography variant="body2">Lower the number, choose a longer period, or untick those timeframes.</Typography>
            </Alert>
          )}
        </Box>
      )}
    </Box>
  );
}

export default ImpactThreshold;
