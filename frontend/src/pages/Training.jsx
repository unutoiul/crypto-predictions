import PageHeader from '../components/common/PageHeader';
import RunModels from '../components/training/RunModels';
import TrainingLab from '../components/training/TrainingLab';

function Training({ onAddLog, onOpenData }) {
  return (
    <>
      <PageHeader title="Training the one-minute models">
        Under <strong>Market regimes</strong>, choose a downloaded period and select <strong>Start</strong>. The run
        trains the models, then tests them on the final week. This tab shows what the models learned; the{' '}
        <strong>Backtest</strong> view shows what trading on them would have returned. The saved models also feed the
        One-minute signals view.
      </PageHeader>
      <TrainingLab onAddLog={onAddLog} onOpenData={onOpenData} />
      <RunModels />
    </>
  );
}

export default Training;
