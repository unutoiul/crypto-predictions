import { useEffect, useRef } from 'react';
import { Alert, Box, LinearProgress, Paper, Typography } from '@mui/material';

/** Progress bar, current step and log of a background job. */
function JobProgress({ job, title }) {
  const logRef = useRef(null);
  const lineCount = job?.logs?.length || 0;
  useEffect(() => {
    // keep the newest log line in view while the job runs
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [lineCount]);

  if (!job) return null;
  const running = job.status === 'queued' || job.status === 'running';
  const lines = job.logs || [];
  return (
    <Box sx={{ mt: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 0.5 }}>
        <Typography variant="subtitle2" sx={{ flexShrink: 0 }}>
          {title || job.title}
        </Typography>
        <Box sx={{ flexGrow: 1 }}>
          <LinearProgress
            variant={job.status === 'queued' ? 'indeterminate' : 'determinate'}
            value={job.progress || 0}
            color={job.status === 'failed' ? 'error' : 'primary'}
            sx={{ height: 8, borderRadius: 4 }}
          />
        </Box>
        <Typography variant="body2" color="text.secondary" sx={{ minWidth: 44, textAlign: 'right' }}>
          {Math.round(job.progress || 0)}%
        </Typography>
      </Box>
      {running && (
        <Typography variant="caption" color="text.secondary">
          {job.status === 'queued' ? 'Waiting for a free worker…' : [job.phase, job.detail].filter(Boolean).join(': ')}
        </Typography>
      )}
      {job.status === 'failed' && (
        <Alert severity="error" sx={{ mt: 1 }}>
          {job.error || 'The job failed.'}
        </Alert>
      )}
      {lines.length > 0 && (
        <Paper
          ref={logRef}
          variant="outlined"
          sx={{ mt: 1, p: 1, maxHeight: 180, overflow: 'auto', bgcolor: 'background.default', fontFamily: 'monospace' }}
        >
          {lines.slice(-200).map((line, index) => (
            <Typography key={index} component="div" sx={{ fontSize: 12, fontFamily: 'inherit' }}>
              <Box component="span" sx={{ color: 'text.secondary' }}>
                {line.time}
              </Box>{' '}
              {line.message}
            </Typography>
          ))}
        </Paper>
      )}
    </Box>
  );
}

export default JobProgress;
