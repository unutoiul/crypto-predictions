import { memo, Fragment } from 'react';
import { Alert, Box, Chip, Grid, TableCell, TableRow, Typography } from '@mui/material';
import { pct } from '../../utils/format';
import DataTable from '../common/DataTable';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';

const STATE = {
  tailwind: { label: 'Tailwind', color: 'success' },
  neutral: { label: 'Neutral', color: 'default' },
  headwind: { label: 'Headwind', color: 'error' },
};
export const VERDICT = {
  tailwinds: { label: 'Tailwinds', severity: 'success', text: 'Most conditions favour alt-coins.' },
  mixed: { label: 'Mixed', severity: 'info', text: 'Conditions pull both ways.' },
  headwinds: { label: 'Headwinds', severity: 'warning', text: 'Most conditions work against alt-coins.' },
};
const GROUPS = ['Crypto market', 'Risk and positioning', 'Macro'];

function Evidence({ evidence, verdict }) {
  const today = evidence.groups.find((group) => group.name === verdict);
  let reading = 'The stored history is too short to compare the three backdrops.';
  if (evidence.separates === true) {
    reading = 'Over the stored history the score has pointed the right way: weeks that began with tailwinds did better than weeks that began with headwinds.';
  } else if (evidence.separates === false) {
    reading = 'Over the stored history the score has not separated good weeks from bad. Read it as context only.';
  }
  return (
    <>
      <SectionTitle title="What followed each backdrop before"
        note={`Average alt-coin over the following ${evidence.lookahead_days} days, from ${evidence.days} days of history. Weeks overlap, so this is about ${evidence.independent_weeks} independent observations: a lean, not a law.`} />
      <DataTable columns={['Backdrop', 'Days', 'Next week, typical', 'Weeks that rose']}>
        {evidence.groups.map((group) => (
          <TableRow key={group.name} hover selected={group.name === verdict}>
            <TableCell>
              {VERDICT[group.name].label}
              {group.name === verdict && <Typography component="span" variant="caption" color="text.secondary"> today</Typography>}
            </TableCell>
            <TableCell align="right">{group.days}</TableCell>
            <TableCell align="right">{group.days ? pct(group.median) : '–'}</TableCell>
            <TableCell align="right">{group.days ? pct(group.positive, 0, false) : '–'}</TableCell>
          </TableRow>
        ))}
      </DataTable>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
        {reading}{today && today.days < 20 ? ' Few past days looked like today.' : ''}
      </Typography>
    </>
  );
}

/** Market and macro conditions around a trade: each gauge, the overall lean and what it has meant before. */
function BackdropPanel({ backdrop, error }) {
  if (!backdrop) {
    return (
      <SectionCard title="Market backdrop">
        {error ? <Alert severity="warning">The backdrop could not be read: {error}</Alert> : <Loading py={3} />}
      </SectionCard>
    );
  }
  const verdict = VERDICT[backdrop.verdict];
  const rows = [...backdrop.gauges, ...backdrop.context];
  return (
    <SectionCard
      title="Market backdrop"
      subtitle="The conditions a trade is entered into. Each gauge is classed by a fixed rule of thumb as helping or hurting alt-coins; the score is tailwinds minus headwinds."
    >
      <Grid container spacing={3}>
        <Grid item xs={12} lg={5}>
          <Alert severity={verdict.severity} icon={false} sx={{ mb: 1 }}>
            <Typography sx={{ fontSize: 24, fontWeight: 600, lineHeight: 1.3 }}>
              {verdict.label} ({backdrop.score > 0 ? '+' : ''}{backdrop.score})
            </Typography>
            <Typography variant="body2">
              {verdict.text} {backdrop.tailwinds} tailwind{backdrop.tailwinds === 1 ? '' : 's'} and {backdrop.headwinds}{' '}
              headwind{backdrop.headwinds === 1 ? '' : 's'} among {backdrop.gauges.length} gauges.
            </Typography>
          </Alert>
          <Evidence evidence={backdrop.evidence} verdict={backdrop.verdict} />
          {backdrop.unavailable.length > 0 && (
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
              Not available right now, so left out of the score: {backdrop.unavailable.join(', ')}.
            </Typography>
          )}
        </Grid>
        <Grid item xs={12} lg={7}>
          <DataTable columns={['Gauge', { label: 'Reading', align: 'left' }, { label: 'For alt-coins', align: 'right' }]} nowrap={false}>
            {GROUPS.map((group) => (
              <Fragment key={group}>
                <TableRow>
                  <TableCell colSpan={3} sx={{ bgcolor: 'background.default', py: 0.5 }}>
                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600 }}>{group}</Typography>
                  </TableCell>
                </TableRow>
                {rows.filter((row) => row.group === group).map((row) => (
                  <TableRow key={row.key} hover>
                    <TableCell sx={{ maxWidth: 320 }}>
                      {row.label}
                      <Typography variant="caption" color="text.secondary" component="div">{row.why}</Typography>
                    </TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{row.text}</TableCell>
                    <TableCell align="right">
                      {row.state
                        ? <Chip size="small" label={STATE[row.state].label} color={STATE[row.state].color}
                          variant={row.state === 'neutral' ? 'outlined' : 'filled'} />
                        : <Typography variant="caption" color="text.secondary">not scored</Typography>}
                    </TableCell>
                  </TableRow>
                ))}
              </Fragment>
            ))}
          </DataTable>
        </Grid>
      </Grid>
      <Box sx={{ mt: 1 }}>
        <Typography variant="caption" color="text.secondary">
          Sources: Binance, alternative.me, DefiLlama, CoinGecko, Yahoo Finance. {backdrop.coins} alt-coins in the basket.
        </Typography>
      </Box>
    </SectionCard>
  );
}

export default memo(BackdropPanel);
