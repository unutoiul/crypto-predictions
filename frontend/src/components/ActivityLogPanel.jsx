import { Box, Button, IconButton, Paper, Typography } from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';

function ActivityLogPanel({ logs, open, onOpen, onClose }) {
  return (
    <>
      {!open && (
        <Box sx={{ position: 'fixed', right: 16, bottom: 16, zIndex: 1300 }}>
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
            width: 520,
            maxHeight: 520,
            display: 'flex',
            flexDirection: 'column',
            zIndex: 1300,
            borderRadius: 2,
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', p: 1.5, borderBottom: '1px solid #e0e0e0' }}>
            <Typography variant="subtitle1">📋 Activity Log</Typography>
            <IconButton onClick={onClose} size="small" aria-label="Close activity log">
              <CloseIcon />
            </IconButton>
          </Box>
          <Box sx={{ p: 1.5, overflow: 'auto' }}>
            {logs.length === 0 ? (
              <Typography color="text.secondary">No activity yet...</Typography>
            ) : (
              logs.map((log, index) => (
                <Box key={index} sx={{ mb: 0.5 }}>
                  <Typography
                    variant="body2"
                    sx={{ color: log.type === 'error' ? 'error.main' : log.type === 'success' ? 'success.main' : 'text.primary' }}
                  >
                    [{log.timestamp}] {log.message}
                  </Typography>
                </Box>
              ))
            )}
          </Box>
        </Paper>
      )}
    </>
  );
}

export default ActivityLogPanel;
