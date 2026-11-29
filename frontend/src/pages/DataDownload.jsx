import { Box, Button, Typography } from '@mui/material';
import PageHeader from '../components/common/PageHeader';
import PipelineData from '../components/data/PipelineData';

/**
 * Step 1: store the one-minute price history that steps 2 to 5 work on. Nothing else lives here:
 * the paper study keeps its own data sets in its own tab.
 */
function DataDownload({ onAddLog, onNavigate }) {
  return (
    <>
      <PageHeader title="Data Download">
        Choose the coins and how far back, and select <strong>Download</strong>. That is all the next steps need:{' '}
        <strong>Analysis</strong> studies these prices, and <strong>Training</strong>, <strong>Backtest</strong> and
        the <strong>Live Dashboard</strong> build on what it finds.
      </PageHeader>
      <PipelineData onAddLog={onAddLog} />
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1 }}>
        <Typography variant="body2" color="text.secondary">
          The market regimes of the paper, the Market Universe screen and the CSV files belong to the paper study and
          are in its own tab.
        </Typography>
        <Button size="small" onClick={() => onNavigate('/paper#data')} sx={{ textTransform: 'none' }}>
          Open the paper study&apos;s data
        </Button>
      </Box>
    </>
  );
}

export default DataDownload;
