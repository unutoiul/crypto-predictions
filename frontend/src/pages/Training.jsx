import PageHeader from '../components/common/PageHeader';
import BacktestLab from '../components/training/BacktestLab';
import CorrelationExplorer from '../components/training/CorrelationExplorer';

function TrainingBacktest({ onAddLog }) {
  return (
    <>
      <PageHeader title="Training & Backtest">
        Train the lag-strategy models on a market regime, test them on the week they have not seen, and check whether
        the result survives realistic trading conditions.
      </PageHeader>
      <BacktestLab onAddLog={onAddLog} />
      <CorrelationExplorer onAddLog={onAddLog} />
    </>
  );
}

export default TrainingBacktest;
