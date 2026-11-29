import { useState } from 'react';
import { Alert } from '@mui/material';
import PageHeader from '../components/common/PageHeader';
import PipelineData from '../components/data/PipelineData';
import ResearchDatasets from '../components/data/ResearchDatasets';
import PairDownloader from '../components/data/PairDownloader';
import DownloadedData from '../components/data/DownloadedData';

function DataDownload({ onAddLog, onNavigate }) {
  const [downloadCount, setDownloadCount] = useState(0);
  return (
    <>
      <PageHeader title="Data Download">
        Start in <strong>Bars for the four steps</strong>: choose the coins and how far back, and select{' '}
        <strong>Download</strong>. What is stored there is what the <strong>Analysis</strong> tab studies. The
        research data sets and the market screen further down belong to the paper study.
      </PageHeader>
      <PipelineData onAddLog={onAddLog} onNavigate={onNavigate} />
      <ResearchDatasets onAddLog={onAddLog} />
      <PairDownloader onAddLog={onAddLog} onDownloaded={() => setDownloadCount((count) => count + 1)} />
      <DownloadedData onAddLog={onAddLog} refreshTrigger={downloadCount} />
      <Alert severity="info">
        <strong>Tip:</strong> The research data sets feed the Paper study tab. The pair downloads are saved as CSV
        files; one-minute files can be added to the research store with the button under the research data sets.
      </Alert>
    </>
  );
}

export default DataDownload;
