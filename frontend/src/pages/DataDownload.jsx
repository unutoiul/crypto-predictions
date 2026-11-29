import PageHeader from '../components/common/PageHeader';
import PipelineData from '../components/data/PipelineData';

/**
 * Step 1: pick coins from Binance's liquidity ranking and store the one-minute price history that
 * steps 2 to 5 work on.
 */
function DataDownload({ onAddLog }) {
  return (
    <>
      <PageHeader title="Data Download">
        Choose the coins and how far back, and select <strong>Download</strong>. The table lists every coin trading
        on Binance with its liquidity today: high, mid or low. That is all the next steps need:{' '}
        <strong>Analysis</strong> studies these prices, and <strong>Training</strong>, <strong>Backtest</strong> and
        the <strong>Live Dashboard</strong> build on what it finds.
      </PageHeader>
      <PipelineData onAddLog={onAddLog} />
    </>
  );
}

export default DataDownload;
