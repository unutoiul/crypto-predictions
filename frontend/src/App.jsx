import { useState, useEffect } from 'react';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { Box, Container, AppBar, Toolbar, Typography, Tabs, Tab, Tooltip } from '@mui/material';
import Dashboard from './components/Dashboard';
import TrainingMonitor from './components/TrainingMonitor';
import PairsMonitor from './components/PairsMonitor';
import LagAnalysis from './components/LagAnalysis';
import ActivityLogPanel from './components/ActivityLogPanel';
import researchApi from './services/research';

// Create light theme with Material-UI design principles
const lightTheme = createTheme({
  palette: {
    mode: 'light',
    primary: {
      main: '#2e7d32', // Green for UP (MUI Green 800)
    },
    secondary: {
      main: '#d32f2f', // Red for DOWN (MUI Red 700)
    },
    background: {
      default: '#fafafa',
      paper: '#ffffff',
    },
    warning: {
      main: '#ed6c02', // Orange for caution (MUI Orange)
    },
    success: {
      main: '#2e7d32',
    },
    error: {
      main: '#d32f2f',
    },
    info: {
      main: '#0288d1',
    },
  },
  typography: {
    fontFamily: '"Roboto", "Helvetica", "Arial", sans-serif',
    h4: {
      fontWeight: 600,
      color: '#212121',
    },
    h6: {
      fontWeight: 600,
      color: '#424242',
    },
    body1: {
      color: '#616161',
    },
    body2: {
      color: '#757575',
    },
  },
  components: {
    MuiCard: {
      styleOverrides: {
        root: {
          backgroundImage: 'none',
          boxShadow: '0px 2px 4px rgba(0,0,0,0.1)',
          borderRadius: 8,
        },
      },
    },
    MuiAppBar: {
      styleOverrides: {
        root: {
          boxShadow: '0px 1px 3px rgba(0,0,0,0.12)',
        },
      },
    },
  },
});

// One tab per stage of the workflow: watch, get data, analyse, train and test.
const tabPaths = ['/', '/download', '/analysis', '/training'];
const HEALTH_INTERVAL_MS = 10000;

const normalizePath = (path) => {
  if (path.length > 1 && path.endsWith('/')) {
    return path.slice(0, -1);
  }
  return path;
};

const getTabIndexFromPath = () => {
  const path = normalizePath(window.location.pathname);
  const index = tabPaths.indexOf(path);
  return index >= 0 ? index : 0;
};

const updateTabPath = (index, replace = false) => {
  const path = tabPaths[index] || tabPaths[0];
  if (replace) {
    window.history.replaceState(null, '', path);
  } else {
    window.history.pushState(null, '', path);
  }
};

function App() {
  const [connected, setConnected] = useState(false);
  const [health, setHealth] = useState(null);
  const [currentTab, setCurrentTab] = useState(() => getTabIndexFromPath());
  const [activityLogs, setActivityLogs] = useState([]);
  const [logOpen, setLogOpen] = useState(false);

  // Connection indicator: poll the backend's health endpoint.
  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const data = await researchApi.health();
        if (!cancelled) {
          setConnected(true);
          setHealth(data);
        }
      } catch (error) {
        if (!cancelled) {
          setConnected(false);
        }
      }
    };
    check();
    const timer = setInterval(check, HEALTH_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    const handlePopState = () => {
      setCurrentTab(getTabIndexFromPath());
    };
    window.addEventListener('popstate', handlePopState);
    if (normalizePath(window.location.pathname) !== tabPaths[currentTab]) {
      updateTabPath(currentTab, true);
    }
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const openTab = (index) => {
    updateTabPath(index);
    setCurrentTab(index);
  };

  const handleTabChange = (event, newValue) => {
    openTab(newValue);
  };

  const addLog = (message, type = 'info') => {
    const timestamp = new Date().toLocaleTimeString();
    setActivityLogs(prev => [...prev, { timestamp, message, type }]);
  };

  return (
    <ThemeProvider theme={lightTheme}>
      <CssBaseline />
      <Box sx={{ flexGrow: 1, minHeight: '100vh' }}>
        {/* AppBar */}
        <AppBar position="static" elevation={0} sx={{ bgcolor: 'background.paper' }}>
          <Toolbar>
            <Typography variant="h6" component="div" sx={{ flexGrow: 1 }}>
              🚀 Crypto Correlation System
            </Typography>
            <Tooltip
              arrow
              title={connected
                ? `Backend ${researchApi.baseUrl} · engine ${health?.engine_version || ''}${health?.active_jobs ? ` · ${health.active_jobs} job(s) running` : ''}`
                : `Backend not reachable at ${researchApi.baseUrl}`}
            >
              <Box
                sx={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1.5,
                }}
              >
                <Box
                  sx={{
                    width: 10,
                    height: 10,
                    borderRadius: '50%',
                    bgcolor: connected ? 'primary.main' : 'error.main',
                  }}
                />
                <Typography variant="body2" color="text.secondary">
                  {connected ? 'Connected' : 'Disconnected'}
                </Typography>
              </Box>
            </Tooltip>
          </Toolbar>

          {/* Navigation Tabs */}
          <Tabs
            value={currentTab}
            onChange={handleTabChange}
            variant="scrollable"
            scrollButtons="auto"
            sx={{
              bgcolor: 'background.default',
              '& .MuiTabs-indicator': {
                bgcolor: 'primary.main',
              },
            }}
          >
            <Tab label="📊 Live Dashboard" />
            <Tab label="📥 Data Download" />
            <Tab label="🔬 Lag Analysis" />
            <Tab label="🎓 Training & Backtest" />
          </Tabs>
        </AppBar>

        {/* Main Content */}
        <Container maxWidth={false} sx={{ py: 4, px: { xs: 2, md: 6, xl: 16 } }}>
          {currentTab === 0 && <Dashboard connected={connected} onOpenTraining={() => openTab(3)} />}
          {currentTab === 1 && <PairsMonitor onAddLog={addLog} />}
          {currentTab === 2 && <LagAnalysis onAddLog={addLog} />}
          {currentTab === 3 && <TrainingMonitor onAddLog={addLog} />}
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
