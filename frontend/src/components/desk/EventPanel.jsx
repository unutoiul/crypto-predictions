import { memo } from 'react';
import { Alert, Grid, TableCell, TableRow, Typography } from '@mui/material';
import { CHART_COLORS, VALUE_FORMATS, groupedBarOptions } from '../../theme/charts';
import { countdown, localDateTime, pct } from '../../utils/format';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import SectionTitle from '../common/SectionTitle';

const HOUR_MS = 3600000;
export const SOON_MS = 24 * HOUR_MS;
const WINDOW_LABEL = { 1: 'Release hour', 4: 'Next 4 hours', 24: 'Next 24 hours' };
const WINDOW_COLOR = { 1: CHART_COLORS.accent, 4: CHART_COLORS.alternate, 24: CHART_COLORS.context };

const move = (stats) => (stats ? `±${pct(stats.typical_move, 1, false)} (${stats.times_normal.toFixed(1)}×)` : '–');

function direction(stats) {
  if (!stats) return '–';
  const base = `up ${stats.ups} of ${stats.events}`;
  return stats.lean ? `${base}: leaned ${stats.lean}` : `${base}: no lean`;
}

/** One sentence on what the next event has meant for prices before. */
export function eventOutlook(event, studies) {
  const study = studies[event.kind];
  const hour = study?.windows['1'];
  if (!hour) return `${event.label}: no history of this event is stored.`;
  return `${event.label}: in the hour of the last ${hour.btc.events} releases Bitcoin typically moved `
    + `±${pct(hour.btc.typical_move, 1, false)} and the average alt-coin ±${pct(hour.alts.typical_move, 1, false)}, `
    + `${hour.alts.times_normal.toFixed(1)} times an ordinary hour.`;
}

/** Scheduled events ahead, and how far prices moved around the same kind of event before. */
function EventPanel({ events, error }) {
  if (!events) {
    return (
      <SectionCard title="Event risk">
        {error ? <Alert severity="warning">The calendar could not be read: {error}</Alert> : <Loading py={3} />}
      </SectionCard>
    );
  }
  const { studies } = events;
  const ahead = events.upcoming.slice(0, 8);
  const next = ahead[0];
  const kinds = Object.keys(studies);
  const windows = kinds.length ? Object.keys(studies[kinds[0]].windows) : [];
  return (
    <SectionCard
      title="Event risk"
      subtitle="Nobody can forecast whether a release beats expectations. What can be measured is how far prices moved around the last ones, and whether they leaned one way."
    >
      {next && next.time_ms - events.now_ms < SOON_MS && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          In {countdown(next.time_ms, events.now_ms)}: {eventOutlook(next, studies)} Stops sized for an ordinary
          hour are too tight around it.
        </Alert>
      )}
      <Grid container spacing={3}>
        <Grid item xs={12} lg={7}>
          <SectionTitle title="Coming up" note="Typical move of the average alt-coin, and how many times an ordinary move that is. Times are yours." />
          <DataTable columns={[{ label: 'When', align: 'left' }, { label: 'In', align: 'right' }, { label: 'Event', align: 'left' },
            'Release hour', 'Next 24 hours', { label: 'Direction, 24 hours', align: 'right' }]} nowrap={false}>
            {ahead.map((event) => {
              const found = studies[event.kind]?.windows;
              return (
                <TableRow key={`${event.kind}-${event.time_ms}-${event.label}`} hover>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{localDateTime(event.time_ms)}</TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{countdown(event.time_ms, events.now_ms)}</TableCell>
                  <TableCell>
                    {event.label}
                    {event.forecast && (
                      <Typography variant="caption" color="text.secondary" component="div">
                        expected {event.forecast}{event.previous ? `, previous ${event.previous}` : ''}
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{move(found?.['1']?.alts)}</TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{move(found?.['24']?.alts)}</TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{direction(found?.['24']?.alts)}</TableCell>
                </TableRow>
              );
            })}
          </DataTable>
          {events.outdated.length > 0 && (
            <Alert severity="info" sx={{ mt: 1 }}>
              No date ahead is listed for: {events.outdated.join(', ')}. Add next year&apos;s dates to
              backend/config/events.yaml.
            </Alert>
          )}
          {!events.feed_available && (
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
              This week&apos;s public calendar could not be reached; only the stored dates are shown.
            </Typography>
          )}
        </Grid>
        <Grid item xs={12} lg={5}>
          <SectionTitle title="How much larger than an ordinary move?"
            note="Typical move of the average alt-coin around past events, as a multiple of the same hours on ordinary days. 1× means the event made no difference." />
          {kinds.length > 0 ? (
            <Chart options={groupedBarOptions({
              categories: kinds.map((kind) => `${studies[kind].label} (${studies[kind].events})`),
              series: windows.map((window) => ({
                name: WINDOW_LABEL[window] || `${window} hours`, color: WINDOW_COLOR[window] || CHART_COLORS.context,
                values: kinds.map((kind) => studies[kind].windows[window]?.alts.times_normal ?? null),
              })),
              format: VALUE_FORMATS.times, axisSuffix: '×', baseline: 1, min: 0,
            })} />
          ) : (
            <Typography variant="body2" color="text.secondary">Not enough past events in the stored history.</Typography>
          )}
        </Grid>
      </Grid>
    </SectionCard>
  );
}

export default memo(EventPanel);
