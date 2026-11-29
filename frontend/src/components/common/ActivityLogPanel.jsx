import { useEffect, useRef } from 'react';
import { Box, Button, IconButton, Paper, Typography } from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import { useActivityLog } from '../../hooks/useActivityLog';
import ConnectionStatus from './ConnectionStatus';

const LOG_COLOR = { error: 'error.main', success: 'success.main', warning: 'warning.main' };

/**
 * Everything the app and its background jobs reported, newest at the bottom.
 * The backend connection status sits beside it, so it stays in view on every page and scroll position.
 */
function ActivityLogPanel({ connected, health }) {
  const { logs, open, openLog, closeLog, clear } = useActivityLog();
  const body = useRef(null);

  useEffect(() => {
    // keep the newest line in view
    if (open && body.current) body.current.scrollTop = body.current.scrollHeight;
  }, [open, logs.length]);

  return (
    <>
      {!open && (
        <Box sx={{ position: 'fixed', right: 16, bottom: 16, zIndex: 'modal', display: 'flex', alignItems: 'center', gap: 1 }}>
          <Paper elevation={3} sx={{ px: 1.5, py: 0.5, borderRadius: 999 }}>
            <ConnectionStatus connected={connected} health={health} />
          </Paper>
          <Button variant="contained" size="small" onClick={openLog}>Activity Log</Button>
        </Box>
      )}
      {open && (
        <Paper
          elevation={6}
          sx={{
            position: 'fixed',
            right: 16,
            bottom: 16,
            width: 'min(620px, calc(100vw - 32px))',
            maxHeight: 'min(560px, calc(100vh - 32px))',
            display: 'flex',
            flexDirection: 'column',
            zIndex: 'modal',
            borderRadius: 2,
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, p: 1.5, borderBottom: 1, borderColor: 'divider' }}>
            <Typography variant="subtitle1">Activity Log</Typography>
            <Box sx={{ ml: 1.5, flexGrow: 1 }}>
              <ConnectionStatus connected={connected} health={health} />
            </Box>
            <Button size="small" onClick={clear} disabled={logs.length === 0}>Clear</Button>
            <IconButton onClick={closeLog} size="small" aria-label="Close activity log">
              <CloseIcon />
            </IconButton>
          </Box>
          <Box ref={body} sx={{ p: 1.5, overflow: 'auto', fontFamily: 'monospace' }} role="log" aria-live="polite">
            {logs.length === 0 ? (
              <Typography color="text.secondary">No activity yet...</Typography>
            ) : (
              logs.map((log, index) => (
                <Typography key={index} component="div" sx={{ mb: 0.25, fontSize: 12, fontFamily: 'inherit', color: LOG_COLOR[log.type] || 'text.primary' }}>
                  <Box component="span" sx={{ color: 'text.secondary' }}>{log.timestamp}</Box>{' '}
                  {log.source && <Box component="span" sx={{ color: 'text.secondary' }}>{log.source} · </Box>}
                  {log.message}
                </Typography>
              ))
            )}
          </Box>
        </Paper>
      )}
    </>
  );
}

export default ActivityLogPanel;
