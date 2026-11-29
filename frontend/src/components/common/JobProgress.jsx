import { Alert, Box, Button, LinearProgress, Typography } from '@mui/material';
import { useActivityLog } from '../../hooks/useActivityLog';

/**
 * Progress bar and current step of a background job. Its log lines go to the Activity log;
 * the button beside the bar opens it.
 */
function JobProgress({ job, title }) {
  const { openLog } = useActivityLog();
  const lineCount = job?.logs?.length || 0;

  if (!job) return null;
  const running = job.status === 'queued' || job.status === 'running';
  const last = job.logs?.[job.logs.length - 1]?.message;
  return (
    <Box sx={{ mt: 2 }}>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', columnGap: 2, rowGap: 0.5, mb: 0.5 }}>
        <Typography variant="subtitle2" sx={{ flexShrink: 0 }}>
          {title || job.title}
        </Typography>
        <Box sx={{ flex: '1 1 160px' }}>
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
        {lineCount > 0 && <Button size="small" onClick={openLog} sx={{ textTransform: 'none' }}>Log ({lineCount})</Button>}
      </Box>
      {running && (
        <Typography variant="caption" color="text.secondary" component="div">
          {job.status === 'queued' ? 'Waiting for a free worker…' : [job.phase, job.detail].filter(Boolean).join(': ')}
        </Typography>
      )}
      {!running && job.status === 'completed' && last && (
        <Typography variant="caption" color="text.secondary" component="div">{last}</Typography>
      )}
      {job.status === 'failed' && (
        <Alert severity="error" sx={{ mt: 1 }}>
          {job.error || 'The job failed.'} The Activity log has every line it wrote.
        </Alert>
      )}
    </Box>
  );
}

export default JobProgress;
