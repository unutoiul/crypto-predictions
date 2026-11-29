import { useState, useEffect } from 'react';
import { ThemeProvider } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { Box, Container, AppBar, Toolbar, Typography, Tabs, Tab, Tooltip } from '@mui/material';
import SensorsIcon from '@mui/icons-material/Sensors';
import DownloadIcon from '@mui/icons-material/Download';
import QueryStatsIcon from '@mui/icons-material/QueryStats';
import ModelTrainingIcon from '@mui/icons-material/ModelTraining';
import ShowChartIcon from '@mui/icons-material/ShowChart';
import { theme } from './theme/theme';
import LiveDashboard from './pages/LiveDashboard';
import DataDownload from './pages/DataDownload';
import LagAnalysis from './pages/LagAnalysis';
import TrainingBacktest from './pages/TrainingBacktest';
import ActivityLogPanel from './components/common/ActivityLogPanel';
import api from './services/api';

// One tab per stage of the workflow: watch, get data, analyse, train and test.
const TABS = [
  { path: '/', label: 'Live Dashboard', Icon: SensorsIcon },
  { path: '/download', label: 'Data Download', Icon: DownloadIcon },
  { path: '/analysis', label: 'Lag Analysis', Icon: QueryStatsIcon },
  { path: '/training', label: 'Training & Backtest', Icon: ModelTrainingIcon },
];
const HEALTH_INTERVAL_MS = 10000;

const normalizePath = (path) => (path.length > 1 && path.endsWith('/') ? path.slice(0, -1) : path);

const getTabIndexFromPath = () => {
  const index = TABS.findIndex((tab) => tab.path === normalizePath(window.location.pathname));
  return index >= 0 ? index : 0;
};

const updateTabPath = (index, replace = false) => {
  const { path } = TABS[index] || TABS[0];
  window.history[replace ? 'replaceState' : 'pushState'](null, '', path);
};

/** Connection indicator: polls the backend's health endpoint. */
function useBackendHealth() {
  const [connected, setConnected] = useState(false);
  const [health, setHealth] = useState(null);

  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const data = await api.health();
        if (!cancelled) {
          setConnected(true);
          setHealth(data);
        }
      } catch (error) {
        if (!cancelled) setConnected(false);
      }
    };
    check();
    const timer = setInterval(check, HEALTH_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  return { connected, health };
}

function ConnectionStatus({ connected, health }) {
  const title = connected
    ? `Backend ${api.baseUrl} · engine ${health?.engine_version || ''}${health?.active_jobs ? ` · ${health.active_jobs} job(s) running` : ''}`
    : `Backend not reachable at ${api.baseUrl}`;
  return (
    <Tooltip arrow title={title}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
        <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: connected ? 'success.main' : 'error.main' }} />
        <Typography variant="body2" color="text.secondary">
          {connected ? 'Connected' : 'Disconnected'}
        </Typography>
      </Box>
    </Tooltip>
  );
}

function App() {
  const { connected, health } = useBackendHealth();
  const [currentTab, setCurrentTab] = useState(() => getTabIndexFromPath());
  const [activityLogs, setActivityLogs] = useState([]);
  const [logOpen, setLogOpen] = useState(false);

  useEffect(() => {
    const handlePopState = () => setCurrentTab(getTabIndexFromPath());
    window.addEventListener('popstate', handlePopState);
    if (normalizePath(window.location.pathname) !== TABS[currentTab].path) {
      updateTabPath(currentTab, true);
    }
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const openTab = (index) => {
    updateTabPath(index);
    setCurrentTab(index);
  };

  const addLog = (message, type = 'info') => {
    const timestamp = new Date().toLocaleTimeString();
    setActivityLogs((prev) => [...prev, { timestamp, message, type }]);
  };

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <Box sx={{ minHeight: '100vh' }}>
        <AppBar position="static" elevation={0} color="inherit">
          <Toolbar sx={{ gap: 1.5 }}>
            <ShowChartIcon color="primary" />
            <Typography variant="h6" component="div" sx={{ flexGrow: 1 }}>
              Crypto Correlation System
            </Typography>
            <ConnectionStatus connected={connected} health={health} />
          </Toolbar>
          <Tabs value={currentTab} onChange={(event, index) => openTab(index)} variant="scrollable" scrollButtons="auto"
            sx={{ bgcolor: 'background.default' }}>
            {TABS.map(({ path, label, Icon }) => (
              <Tab key={path} label={label} icon={<Icon fontSize="small" />} iconPosition="start" sx={{ minHeight: 48 }} />
            ))}
          </Tabs>
        </AppBar>

        <Container maxWidth="xl" sx={{ py: 4 }}>
          {currentTab === 0 && <LiveDashboard connected={connected} onOpenTraining={() => openTab(3)} />}
          {currentTab === 1 && <DataDownload onAddLog={addLog} />}
          {currentTab === 2 && <LagAnalysis onAddLog={addLog} />}
          {currentTab === 3 && <TrainingBacktest onAddLog={addLog} />}
        </Container>
        <ActivityLogPanel
          logs={activityLogs}
          open={logOpen}
          onOpen={() => setLogOpen(true)}
          onClose={() => setLogOpen(false)}
        />
      </Box>
    </ThemeProvider>
  );
}

export default App;
