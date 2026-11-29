import { useState } from 'react';
import { Box, Tab, Tabs, Typography } from '@mui/material';
import PageHeader from '../components/common/PageHeader';
import MinuteSignals from '../components/paper/MinuteSignals';
import Backtest from './Backtest';
import LagAnalysis from './LagAnalysis';
import Training from './Training';

const VIEWS = [
  { key: 'analysis', label: 'Lag analysis' },
  { key: 'training', label: 'Training' },
  { key: 'backtest', label: 'Backtest' },
  { key: 'signals', label: 'One-minute signals' },
];

/**
 * The one-minute lag strategy of Kurihara and Matsumoto (2026), rebuilt and tested as the paper
 * describes it. A study of its own: it does not feed the four steps of the pipeline.
 */
function PaperStudy({ onAddLog, connected }) {
  const [view, setView] = useState('analysis');
  return (
    <>
      {/* each part below carries its own page title, so this introduction is plain text */}
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        <strong>Paper study.</strong> The one-minute strategy of Kurihara and Matsumoto (2026) rebuilt as the paper
        describes it: the lag between Bitcoin and small coins minute by minute, an entry and a hold model per coin,
        and a backtest that shows where the published result holds and where realistic fills remove it. It stands
        apart from the four steps; its research data sets are downloaded in the Data Download tab.
      </Typography>
      <Tabs value={view} onChange={(event, value) => setView(value)} aria-label="Parts of the paper study"
        variant="scrollable" allowScrollButtonsMobile sx={{ mb: 3, borderBottom: 1, borderColor: 'divider' }}>
        {VIEWS.map((item) => <Tab key={item.key} value={item.key} label={item.label} sx={{ textTransform: 'none' }} />)}
      </Tabs>
      <Box>
        {view === 'analysis' && <LagAnalysis onAddLog={onAddLog} />}
        {view === 'training' && <Training onAddLog={onAddLog} />}
        {view === 'backtest' && <Backtest />}
        {view === 'signals' && (
          <>
            <PageHeader title="One-minute signals">
              The entry and hold models of a trained run, read live: what they say about the minute that is starting.
              The Backtest view shows why these are a monitor of the lead-lag effect and not trade signals.
            </PageHeader>
            <MinuteSignals connected={connected} onOpenTraining={() => setView('training')} />
          </>
        )}
      </Box>
    </>
  );
}

export default PaperStudy;
