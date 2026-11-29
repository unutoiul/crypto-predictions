import { useState } from 'react';
import PageHeader from '../common/PageHeader';
import DownloadedData from '../data/DownloadedData';
import PairDownloader from '../data/PairDownloader';
import ResearchDatasets from '../data/ResearchDatasets';

/**
 * Everything the paper study downloads: the market regimes it was tested on, the market screen
 * that shows which coins follow Bitcoin late today, and the CSV files saved from that screen.
 */
function PaperData({ onAddLog }) {
  const [downloadCount, setDownloadCount] = useState(0);
  return (
    <>
      <PageHeader title="Data for the paper study">
        Start with <strong>Research Data Sets</strong>: download the market periods the paper tested, and the lag
        analysis, training and backtest of this tab can run on them. <strong>Market Universe</strong> is
        today&apos;s market instead: every coin ranked by how often it trades, with how late it follows Bitcoin.
        Coins ticked there are saved as CSV files, listed at the bottom; one-minute files can be added to the
        research data with the button under the research data sets.
      </PageHeader>
      <ResearchDatasets onAddLog={onAddLog} />
      <PairDownloader onAddLog={onAddLog} onDownloaded={() => setDownloadCount((count) => count + 1)} />
      <DownloadedData onAddLog={onAddLog} refreshTrigger={downloadCount} />
    </>
  );
}

export default PaperData;
