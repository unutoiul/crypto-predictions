import { useEffect, useState } from 'react';
import { Box, ButtonBase, Grid, Paper, Typography } from '@mui/material';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline';
import RemoveCircleOutlineIcon from '@mui/icons-material/RemoveCircleOutline';
import api from '../../services/api';
import { countdown } from '../../utils/format';
import { VERDICT } from '../desk/BackdropPanel';
import { SOON_MS, eventOutlook } from '../desk/EventPanel';

const ICON = {
  good: <CheckCircleOutlineIcon color="success" />,
  caution: <ErrorOutlineIcon color="warning" />,
  neutral: <RemoveCircleOutlineIcon color="disabled" />,
};
const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/**
 * The two questions around any signal: is the market helping, and is an event about to move
 * prices? Both come from the market context view; this is their one-line answer. Nothing is
 * shown until the market context has been set up.
 */
function ContextStrip({ connected, onOpen }) {
  const [backdrop, setBackdrop] = useState(null);
  const [events, setEvents] = useState(null);

  useEffect(() => {
    if (!connected) return;
    api.deskBackdrop().then(setBackdrop).catch(() => setBackdrop(null));
    api.deskEvents().then(setEvents).catch(() => setEvents(null));
  }, [connected]);

  if (!backdrop && !events) return null;
  const next = events?.upcoming[0];
  const soon = next && next.time_ms - events.now_ms < SOON_MS;
  const lines = [];
  if (backdrop) {
    lines.push({
      question: 'Is the market helping?',
      state: backdrop.verdict === 'tailwinds' ? 'good' : backdrop.verdict === 'headwinds' ? 'caution' : 'neutral',
      answer: `${VERDICT[backdrop.verdict].label}: ${count(backdrop.tailwinds, 'tailwind')} and ${count(backdrop.headwinds, 'headwind')} among ${backdrop.gauges.length} gauges.`,
    });
  }
  if (events) {
    lines.push({
      question: 'Is an event about to move prices?',
      state: soon ? 'caution' : 'good',
      answer: !next ? 'Nothing is scheduled in the stored calendar.'
        : `${soon ? 'Yes' : 'Not within a day'}. Next in ${countdown(next.time_ms, events.now_ms)}: ${eventOutlook(next, events.studies)}`,
    });
  }
  return (
    <Grid container spacing={2} sx={{ mb: 3 }}>
      {lines.map((line) => (
        <Grid item xs={12} md={6} key={line.question}>
          <ButtonBase onClick={onOpen} sx={{ display: 'block', width: '100%', height: '100%', textAlign: 'left', borderRadius: 1 }}
            aria-label={`${line.question} Open the market context`}>
            <Paper variant="outlined" sx={{ p: 2, height: '100%', display: 'flex', gap: 1.5 }}>
              <Box sx={{ pt: 0.25 }}>{ICON[line.state]}</Box>
              <Box>
                <Typography variant="subtitle2">{line.question}</Typography>
                <Typography variant="body2" color="text.secondary">{line.answer}</Typography>
              </Box>
            </Paper>
          </ButtonBase>
        </Grid>
      ))}
    </Grid>
  );
}

export default ContextStrip;
