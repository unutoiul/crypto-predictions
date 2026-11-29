import { Box, Card, CardContent, Chip, LinearProgress, Typography } from '@mui/material';
import { pct, price, signColor } from '../../utils/format';
import { explain } from '../../utils/termHelp';
import HelpLabel from '../common/HelpLabel';

const ACTION = {
  enter: { label: 'Enter', color: 'primary', variant: 'filled', help: 'the entry model expects the next minute to clear the entry threshold' },
  hold: { label: 'Hold only', color: 'info', variant: 'outlined', help: 'keep an open position, but do not open a new one' },
  stay_out: { label: 'Stay out', color: 'default', variant: 'outlined', help: 'neither model expects the next minute to pay' },
};

function Probability({ label, value, help }) {
  return (
    <Box sx={{ mb: 1 }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between' }}>
        <Typography variant="caption" color="text.secondary"><HelpLabel label={label} help={help} /></Typography>
        <Typography variant="caption" sx={{ fontWeight: 600 }}>{pct(value, 0, false)}</Typography>
      </Box>
      <LinearProgress variant="determinate" value={(value || 0) * 100} color={value > 0.5 ? 'primary' : 'inherit'}
        sx={{ height: 6, borderRadius: 3, color: 'text.disabled' }} />
    </Box>
  );
}

/** What the saved models say about one coin right now. */
function SignalTile({ signal, leader }) {
  const ok = signal.status === 'ok' || signal.status === 'stale';
  const action = ACTION[signal.action];
  return (
    <Card sx={{ height: '100%' }}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="h6">{signal.symbol}</Typography>
          {ok && action ? (
            <Chip label={action.label} color={action.color} variant={action.variant} size="small" />
          ) : (
            <Chip label="No data" size="small" variant="outlined" />
          )}
        </Box>
        {ok ? (
          <>
            <Typography sx={{ fontSize: 20, fontWeight: 600, mb: 1 }}>{price(signal.price)}</Typography>
            <Probability label="Entry model: next minute clears the entry threshold" value={signal.p_entry}
              help={explain('The model’s estimate of how likely the next minute’s price move is to beat its target for buying.',
                '70% means the model puts the chance at 7 in 10.')} />
            <Probability label="Hold model: next minute clears the hold threshold" value={signal.p_hold}
              help={explain('The model’s estimate of how likely the next minute’s price move is to beat its target for keeping a coin.',
                'If the hold target is zero, 60% means the model gives a price rise a 6 in 10 chance.')} />
            <Typography variant="caption" color="text.secondary" component="div">
              Last minute: {leader}{' '}
              <Box component="span" sx={{ color: signColor(signal.leader_return) }}>{pct(signal.leader_return, 3)}</Box>
              {' · '}{signal.symbol}{' '}
              <Box component="span" sx={{ color: signColor(signal.alt_return) }}>{pct(signal.alt_return, 3)}</Box>
              {' · '}{signal.last_bar_trades} trade{signal.last_bar_trades === 1 ? '' : 's'}
            </Typography>
            {action && (
              <Typography variant="caption" color="text.secondary" component="div">
                {action.label}: {action.help}.
              </Typography>
            )}
            {signal.status === 'stale' && (
              <Typography variant="caption" color="warning.main" component="div">{signal.note}</Typography>
            )}
          </>
        ) : (
          <Typography variant="body2" color="text.secondary">
            {signal.note || 'This pair is not available on Binance right now.'}
          </Typography>
        )}
      </CardContent>
    </Card>
  );
}

export default SignalTile;
