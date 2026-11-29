import { Box, Button, IconButton, Paper, Typography } from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';

const LOG_COLOR = { error: 'error.main', success: 'success.main', warning: 'warning.main' };

function ActivityLogPanel({ logs, open, onOpen, onClose }) {
  return (
    <>
      {!open && (
        <Box sx={{ position: 'fixed', right: 16, bottom: 16, zIndex: 'modal' }}>
          <Button variant="contained" size="small" onClick={onOpen}>Activity Log</Button>
        </Box>
      )}
      {open && (
        <Paper
          elevation={6}
          sx={{
            position: 'fixed',
            right: 16,
            bottom: 16,
            width: 'min(520px, calc(100vw - 32px))',
            maxHeight: 520,
            display: 'flex',
            flexDirection: 'column',
            zIndex: 'modal',
            borderRadius: 2,
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', p: 1.5, borderBottom: 1, borderColor: 'divider' }}>
            <Typography variant="subtitle1">Activity Log</Typography>
            <IconButton onClick={onClose} size="small" aria-label="Close activity log">
              <CloseIcon />
            </IconButton>
          </Box>
          <Box sx={{ p: 1.5, overflow: 'auto' }}>
            {logs.length === 0 ? (
              <Typography color="text.secondary">No activity yet...</Typography>
            ) : (
              logs.map((log, index) => (
                <Typography key={index} variant="body2" sx={{ mb: 0.5, color: LOG_COLOR[log.type] || 'text.primary' }}>
                  [{log.timestamp}] {log.message}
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
