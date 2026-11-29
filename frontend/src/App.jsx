import { useState, useEffect } from 'react';
import { ThemeProvider } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { Box, Button, Container, AppBar, Toolbar, Typography } from '@mui/material';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import ShowChartIcon from '@mui/icons-material/ShowChart';
import { theme } from './theme/theme';
import LiveDashboard from './pages/LiveDashboard';
import DataDownload from './pages/DataDownload';
import Study from './pages/Study';
import Patterns from './pages/Patterns';
import Strategies from './pages/Strategies';
import PaperStudy from './pages/PaperStudy';
import ActivityLogPanel from './components/common/ActivityLogPanel';
import WorkflowTabs, { tabId } from './components/common/WorkflowTabs';
import { ActivityLogProvider, useActivityLog } from './hooks/useActivityLog';
import { PipelineProvider } from './hooks/usePipeline';
import { RunsProvider } from './hooks/useRuns';
import api from './services/api';

// The four steps after the download read each other's results; the paper study stands apart from them.
const TABS = [
  { path: '/download', label: 'Data Download', shortLabel: 'Get data', Page: DataDownload },
  { path: '/analysis', label: 'Analysis', shortLabel: 'Study', Page: Study },
  { path: '/training', label: 'Training', shortLabel: 'Train', Page: Patterns },
  { path: '/backtest', label: 'Backtest', shortLabel: 'Test', Page: Strategies },
  { path: '/live', label: 'Live Dashboard', shortLabel: 'Live', Page: LiveDashboard },
  { path: '/paper', label: 'Paper study', shortLabel: 'Paper', Page: PaperStudy, extra: true },
];
const HEALTH_INTERVAL_MS = 10000;

const getTabFromPath = () => {
  const path = window.location.pathname.replace(/\/$/, '');
  return TABS.find((tab) => tab.path === path) || TABS[0];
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

function Shell() {
  const { connected, health } = useBackendHealth();
  const [currentTab, setCurrentTab] = useState(getTabFromPath);
  const { addLog } = useActivityLog();
  const following = TABS[TABS.indexOf(currentTab) + 1];
  const nextTab = following && !following.extra && !currentTab.extra ? following : null;
  const Page = currentTab.Page;

  useEffect(() => {
    const syncTab = () => {
      const tab = getTabFromPath();
      const { pathname, search, hash } = window.location;
      if (pathname !== tab.path) {
        window.history.replaceState(window.history.state, '', tab.path + search + hash);
      }
      setCurrentTab(tab);
    };
    syncTab();
    window.addEventListener('popstate', syncTab);
    return () => window.removeEventListener('popstate', syncTab);
  }, []);

  /** `target` is a tab's path, optionally with the view to open inside it: '/paper#data'. */
  const openTab = (target) => {
    const [path] = target.split('#');
    if (target === currentTab.path) return;
    window.history.pushState(null, '', target);
    setCurrentTab(getTabFromPath());
    document.getElementById(tabId(path))?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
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
          </Toolbar>
          <WorkflowTabs steps={TABS} currentPath={currentTab.path} onNavigate={openTab} />
        </AppBar>

        <Container maxWidth="xl" id="workflow-panel" role="tabpanel" aria-labelledby={tabId(currentTab.path)}
          sx={{ pt: 4, pb: nextTab ? 8 : 4 }}>
          <PipelineProvider>
            <RunsProvider>
              <Page onAddLog={addLog} onNavigate={openTab} connected={connected} />
            </RunsProvider>
          </PipelineProvider>
          {nextTab && (
            <Box sx={{ display: 'flex', justifyContent: 'flex-end', mt: 3 }}>
              <Button variant="outlined" endIcon={<ArrowForwardIcon />} onClick={() => openTab(nextTab.path)}
                sx={{ textTransform: 'none' }}>
                Continue to {nextTab.label}
              </Button>
            </Box>
          )}
        </Container>
        <ActivityLogPanel connected={connected} health={health} />
      </Box>
    </ThemeProvider>
  );
}

/** The activity log wraps everything: any page or background job can write to it. */
function App() {
  return (
    <ActivityLogProvider>
      <Shell />
    </ActivityLogProvider>
  );
}

export default App;
