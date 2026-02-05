import { Card, CardContent, Typography, Box, Paper } from '@mui/material';

function TrainingLog({ logs }) {
  if (!logs || logs.length === 0) {
    return (
      <Card elevation={3}>
        <CardContent>
          <Typography variant="h6" gutterBottom>
            Training Log
          </Typography>
          <Typography color="text.secondary">
            No log entries yet. Training activity will appear here.
          </Typography>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card elevation={3}>
      <CardContent>
        <Typography variant="h6" gutterBottom>
          Training Log
        </Typography>
        <Paper 
          sx={{ 
            maxHeight: 300, 
            overflow: 'auto', 
            p: 2, 
            bgcolor: 'background.default',
            fontFamily: 'monospace',
            fontSize: '0.875rem'
          }}
        >
          {logs.map((log, index) => (
            <Box key={index} sx={{ mb: 0.5 }}>
              <Typography 
                variant="body2" 
                component="pre"
                sx={{ 
                  m: 0, 
                  whiteSpace: 'pre-wrap',
                  color: log.includes('error') ? 'error.main' : 
                         log.includes('success') ? 'success.main' : 
                         'text.primary'
                }}
              >
                {log}
              </Typography>
            </Box>
          ))}
        </Paper>
      </CardContent>
    </Card>
  );
}

export default TrainingLog;
