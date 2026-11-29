import { Box, Tooltip, Typography } from '@mui/material';
import api from '../../services/api';

/** Green or red dot for the backend health check; the tooltip names the backend and its engine version. */
function ConnectionStatus({ connected, health }) {
  const title = connected
    ? `Backend ${api.baseUrl} · engine ${health?.engine_version || ''}${health?.active_jobs ? ` · ${health.active_jobs} job(s) running` : ''}`
    : `Backend not reachable at ${api.baseUrl}`;
  return (
    <Tooltip arrow title={title}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }} role="status">
        <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: connected ? 'success.main' : 'error.main' }} />
        <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>
          {connected ? 'Connected' : 'Disconnected'}
        </Typography>
      </Box>
    </Tooltip>
  );
}

export default ConnectionStatus;
