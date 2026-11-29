import PageHeader from '../components/common/PageHeader';
import RunModels from '../components/training/RunModels';
import TrainingLab from '../components/training/TrainingLab';

function Training({ onAddLog }) {
  return (
    <>
      <PageHeader title="Training">
        Under <strong>Market regimes</strong>, choose a downloaded period and select <strong>Start</strong>. The run
        trains the models, then tests them on the final week. This tab shows what the models learned; the{' '}
        <strong>Backtest</strong> tab shows what trading on them would have returned. The saved models also feed the
        Live Dashboard.
      </PageHeader>
      <TrainingLab onAddLog={onAddLog} />
      <RunModels />
    </>
  );
}

export default Training;
