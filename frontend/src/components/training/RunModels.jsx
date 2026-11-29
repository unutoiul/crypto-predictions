import { Tab, Tabs } from '@mui/material';
import { AUC_EDGES } from '../../theme/heat';
import { useRuns } from '../../hooks/useRuns';
import HeatGrid from '../common/HeatGrid';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';
import FoldModels from './FoldModels';
import ModelQuality from './ModelQuality';

const score = (v) => v.toFixed(3);

/** Entry-model AUC of every coin in every regime of the run: where the models learn and where they do not. */
function RegimeGrid({ results, names }) {
  const symbols = Object.keys(results.regimes[names[0]].baseline.coins);
  return (
    <SectionCard
      title="Entry model in every regime"
      subtitle="AUC on each regime's test week: 0.5 is a coin flip, 1.0 a perfect ranking. A model with nothing to learn stays grey."
    >
      <HeatGrid
        corner="regime \ coin"
        columns={symbols}
        rows={names.map((name) => ({
          key: name,
          label: results.regimes[name].regime.label,
          values: symbols.map((s) => results.regimes[name].baseline.coins[s]?.model.entry.auc ?? null),
        }))}
        format={score}
        edges={AUC_EDGES}
        scale={1}
        zero={0.5}
        legend={{ format: (edge) => (0.5 + edge).toFixed(2), negativeLabel: 'below 0.50' }}
      />
    </SectionCard>
  );
}

/** What the models of the selected run learned. */
function RunModels() {
  const { runId, results, loadingRun, regimeNames, regime, selectRegime } = useRuns();
  if (!runId) return null;
  if (!results) {
    return loadingRun ? <SectionCard title="What the models learned"><Loading py={4} /></SectionCard> : null;
  }
  if (results.walk_forward) {
    return (
      <SectionCard title="What the models learned" subtitle={`Run ${runId}: walk-forward ${results.walk_forward.start} to ${results.walk_forward.end}.`}>
        <FoldModels wf={results.walk_forward} />
      </SectionCard>
    );
  }
  if (regimeNames.length === 0) return null;
  return (
    <>
      {regimeNames.length > 1 && <RegimeGrid results={results} names={regimeNames} />}
      <SectionCard title="What the models learned" subtitle={`Run ${runId}.`}>
        {regimeNames.length > 1 && (
          <Tabs value={regime} onChange={(event, name) => selectRegime(name)} variant="scrollable" sx={{ mb: 2 }}
            aria-label="Market regime">
            {regimeNames.map((name) => (
              <Tab key={name} value={name} label={results.regimes[name].regime.label} sx={{ textTransform: 'none' }} />
            ))}
          </Tabs>
        )}
        <ModelQuality key={regime} result={results.regimes[regime]} config={results.config} />
      </SectionCard>
    </>
  );
}

export default RunModels;
