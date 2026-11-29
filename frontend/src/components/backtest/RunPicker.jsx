import { Box, Button, FormControl, InputLabel, MenuItem, Select, Typography } from '@mui/material';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';
import api from '../../services/api';
import SectionCard from '../common/SectionCard';

/** One line that tells the saved runs apart: when, what was tested, how. */
function describe(run) {
  const when = `${(run.created_at || '').slice(0, 16).replace('T', ' ')} UTC`;
  const wf = run.walk_forward;
  let scope = `Walk-forward ${wf?.start} to ${wf?.end}`;
  if (!wf) scope = run.regimes.length === 1 ? run.regimes[0].label : `${run.regimes.length} market regimes`;
  const how = `${run.selection === 'validation' ? 'validation' : 'in-sample'} thresholds, ${run.feature_set} inputs`;
  return { when, scope, how };
}

/** Choose the saved run whose backtest is shown, and open its files. */
function RunPicker({ runs, runId, onSelect, results }) {
  const csvFiles = Object.values(results?.files || {}).filter((name) => name.endsWith('.csv'));
  return (
    <SectionCard>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 2 }}>
        <FormControl size="small" sx={{ flex: '1 1 380px', maxWidth: 720 }}>
          <InputLabel id="backtest-run">Saved run</InputLabel>
          <Select labelId="backtest-run" label="Saved run" value={runs.some((run) => run.run_id === runId) ? runId : ''}
            onChange={(event) => onSelect(event.target.value)}
            renderValue={(id) => { const run = runs.find((r) => r.run_id === id); const d = run && describe(run); return d ? `${d.scope} · ${d.when}` : id; }}>
            {runs.map((run) => {
              const d = describe(run);
              return (
                <MenuItem key={run.run_id} value={run.run_id}>
                  <Box>
                    <Typography variant="body2">{d.scope} · {d.when}</Typography>
                    <Typography variant="caption" color="text.secondary">{run.run_id} · {d.how}</Typography>
                  </Box>
                </MenuItem>
              );
            })}
          </Select>
        </FormControl>
        {runId && (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1 }}>
            <Button size="small" variant="outlined" startIcon={<OpenInNewIcon />} href={api.reportUrl(runId)}
              target="_blank" rel="noreferrer">
              HTML report
            </Button>
            {csvFiles.map((name) => (
              <Button key={name} size="small" href={api.fileUrl(runId, name)}>{name}</Button>
            ))}
          </Box>
        )}
      </Box>
    </SectionCard>
  );
}

export default RunPicker;
