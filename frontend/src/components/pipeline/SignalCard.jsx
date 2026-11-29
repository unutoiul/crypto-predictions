import { Box, ButtonBase, Card, CardContent, Chip, Typography } from '@mui/material';
import CheckIcon from '@mui/icons-material/Check';
import { countdown, pct } from '../../utils/format';
import { SIGNAL_STATE, quote, signalStateText } from '../../utils/pipeline';
import { EdgeChip, SideChip } from './shared';

function Level({ label, value, move, reached, strong }) {
  return (
    <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, py: 0.25 }}>
      <Typography variant="body2" color="text.secondary" sx={{ width: 68, flexShrink: 0 }}>{label}</Typography>
      <Typography variant="body2" sx={{ fontWeight: strong ? 600 : 400, fontVariantNumeric: 'tabular-nums', flexGrow: 1 }}>
        {quote(value)}
      </Typography>
      {move !== undefined && (
        <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{pct(move, 2)}</Typography>
      )}
      <Box sx={{ width: 18, display: 'flex' }}>
        {reached && <CheckIcon fontSize="small" color="success" aria-label="reached" />}
      </Box>
    </Box>
  );
}

/**
 * One signal that can still be acted on or is still running: direction with its probability,
 * the entry, the stop and the three targets as prices. Clicking it opens the trade plan.
 */
function SignalCard({ signal, now, selected, onSelect }) {
  const direction = signal.side === 'buy' ? 1 : -1;
  const state = SIGNAL_STATE[signal.state] || SIGNAL_STATE.open;
  const rise = signal.side === 'buy' ? signal.probability : 1 - signal.probability;
  const against = signal.probability < 0.5;      // the pattern says one thing, the model's percentage the other
  return (
    <ButtonBase onClick={() => onSelect(signal.id)} sx={{ display: 'block', width: '100%', height: '100%', textAlign: 'left', borderRadius: 2 }}
      aria-pressed={selected} aria-label={`${signal.side} ${signal.symbol}, ${signal.timeframe} bars`}>
      <Card sx={{ height: '100%', outline: selected ? '2px solid' : 'none', outlineColor: 'primary.main' }}>
        <CardContent>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
            <Typography variant="h6" component="div" sx={{ flexGrow: 1 }}>{signal.symbol}</Typography>
            <SideChip side={signal.side} size="medium" />
            <Typography sx={{ fontSize: 22, fontWeight: 600 }}>{pct(signal.probability, 0, false)}</Typography>
          </Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>
            Chance of a rise {pct(rise, 0, false)} · of a fall {pct(1 - rise, 0, false)}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1, minHeight: 40 }}>
            {signal.timeframe} bars · {signal.label}
          </Typography>
          <Level label="Entry" value={signal.entry} strong />
          <Level label="Stop" value={signal.stop} move={signal.stop_pct * direction} />
          {signal.targets.map((target, i) => (
            <Level key={i} label={`Target ${i + 1}`} value={target} move={signal.target_pcts[i] * direction} reached={signal.targets_hit > i} />
          ))}
          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 0.75, mt: 1.5 }}>
            <Chip size="small" color={state.color} variant={signal.fresh ? 'filled' : 'outlined'} label={signalStateText(signal)} />
            <EdgeChip edge={signal.edge} />
            {!signal.passes && <Chip size="small" variant="outlined" color="warning" label="Below the model’s bar" />}
            {signal.passes && against && <Chip size="small" variant="outlined" color="warning" label="Model leans the other way" />}
          </Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
            {signal.fresh ? 'The bar has just closed' : `Running: ${pct(signal.running, 2)} after costs`}
            {' · '}closes in {countdown(signal.expires_ms, now)} at the latest
          </Typography>
        </CardContent>
      </Card>
    </ButtonBase>
  );
}

export default SignalCard;
