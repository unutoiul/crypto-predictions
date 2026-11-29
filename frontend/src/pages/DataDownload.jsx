import { useState } from 'react';
import { Alert } from '@mui/material';
import PageHeader from '../components/common/PageHeader';
import ResearchDatasets from '../components/data/ResearchDatasets';
import PairDownloader from '../components/data/PairDownloader';
import DownloadedData from '../components/data/DownloadedData';

function DataDownload({ onAddLog }) {
  const [downloadCount, setDownloadCount] = useState(0);
  return (
    <>
      <PageHeader title="Data Download">
        Start in <strong>Research Data Sets</strong>. Choose a market period and select <strong>Download</strong>.
        When the Stored column shows all its coins are ready, you can use that period to study price moves or train a model.
      </PageHeader>
      <ResearchDatasets onAddLog={onAddLog} />
      <PairDownloader onAddLog={onAddLog} onDownloaded={() => setDownloadCount((count) => count + 1)} />
      <DownloadedData onAddLog={onAddLog} refreshTrigger={downloadCount} />
      <Alert severity="info">
        <strong>Tip:</strong> The research data sets above feed the Lag Analysis, Training and Backtest tabs. The
        pair downloads are saved as CSV files and can be added to the research store with the button under the research
        data sets.
      </Alert>
    </>
  );
}

export default DataDownload;
