import {
  Box,
  Checkbox,
  Chip,
  CircularProgress,
  FormControl,
  FormControlLabel,
  InputLabel,
  MenuItem,
  Select,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';

/** The settings of a new run. `value` holds them; `onChange` receives the changed fields. */
function BacktestForm({ value, onChange, regimes, loading }) {
  const { mode, selection, featureSet, withControls, selectedRegimes, wfStart, wfEnd } = value;

  const toggleRegime = (name) =>
    onChange({
      selectedRegimes: selectedRegimes.includes(name)
        ? selectedRegimes.filter((n) => n !== name)
        : [...selectedRegimes, name],
    });

  return (
    <>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, alignItems: 'center', mb: 2 }}>
        <ToggleButtonGroup size="small" exclusive value={mode} onChange={(e, next) => next && onChange({ mode: next })}>
          <ToggleButton value="regimes">Market regimes</ToggleButton>
          <ToggleButton value="walk_forward">Walk-forward</ToggleButton>
        </ToggleButtonGroup>
        <FormControl size="small" sx={{ minWidth: 230 }}>
          <InputLabel id="selection-mode">Threshold selection</InputLabel>
          <Select labelId="selection-mode" label="Threshold selection" value={selection}
            onChange={(e) => onChange({ selection: e.target.value })}>
            <MenuItem value="in_sample">On the training data (paper)</MenuItem>
            <MenuItem value="validation">On a held-out validation slice</MenuItem>
          </Select>
        </FormControl>
        <FormControl size="small" sx={{ minWidth: 230 }}>
          <InputLabel id="feature-set">Model inputs</InputLabel>
          <Select labelId="feature-set" label="Model inputs" value={featureSet}
            onChange={(e) => onChange({ featureSet: e.target.value })}>
            <MenuItem value="paper">Two lagged returns (paper)</MenuItem>
            <MenuItem value="extended">Extended (more lags, volatility, trades)</MenuItem>
          </Select>
        </FormControl>
        <Tooltip title="Repeat the procedure with the BTC signal shuffled, random labels, the coin's own return only, and ETH as leader" arrow>
          <FormControlLabel
            control={<Checkbox checked={withControls} onChange={(e) => onChange({ withControls: e.target.checked })} size="small" />}
            label="Run controls"
          />
        </Tooltip>
      </Box>

      {mode === 'regimes' ? (
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 2 }}>
          {loading && <CircularProgress size={22} />}
          {regimes.map((regime) => {
            const chosen = selectedRegimes.includes(regime.name);
            return (
              <Tooltip key={regime.name} arrow
                title={regime.ready ? `${regime.start} → ${regime.end}` : 'Data not downloaded yet: see the Data view of this tab'}>
                <span>
                  <Chip label={regime.label} onClick={() => toggleRegime(regime.name)} disabled={!regime.ready}
                    aria-pressed={chosen} color={chosen ? 'primary' : 'default'} variant={chosen ? 'filled' : 'outlined'} />
                </span>
              </Tooltip>
            );
          })}
        </Box>
      ) : (
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2, alignItems: 'center' }}>
          <TextField size="small" type="date" label="From" value={wfStart}
            onChange={(e) => onChange({ wfStart: e.target.value })} InputLabelProps={{ shrink: true }} />
          <TextField size="small" type="date" label="To" value={wfEnd}
            onChange={(e) => onChange({ wfEnd: e.target.value })} InputLabelProps={{ shrink: true }} />
          <Typography variant="body2" color="text.secondary">
            Rolling folds: train 21 days, test the next 7, move on by 7. Needs downloaded data for the whole range.
          </Typography>
        </Box>
      )}
    </>
  );
}

export default BacktestForm;
