import { useState, useEffect } from 'react';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { Box, Container, AppBar, Toolbar, Typography, Tabs, Tab } from '@mui/material';
import Dashboard from './components/Dashboard';
import TrainingMonitor from './components/TrainingMonitor';
import PairsMonitor from './components/PairsMonitor';
import ActivityLogPanel from './components/ActivityLogPanel';
import { WebSocketManager } from './services/api';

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

function App() {
  const [signals, setSignals] = useState([]);
  const [btcMovement, setBtcMovement] = useState(null);
  const [prices, setPrices] = useState({});
  const [connected, setConnected] = useState(false);
  // WebSocket disabled - not needed for pairs monitor
  // const [wsManager] = useState(() => new WebSocketManager());
  const [currentTab, setCurrentTab] = useState(0);
  const [activityLogs, setActivityLogs] = useState([]);
  const [logOpen, setLogOpen] = useState(false);

  useEffect(() => {
    // WebSocket connection disabled - using REST API only
    // Setup WebSocket callbacks
    // wsManager.onConnect(() => {
    //   console.log('Connected to WebSocket');
    //   setConnected(true);
    // });

    // wsManager.onDisconnect(() => {
    //   console.log('Disconnected from WebSocket');
    //   setConnected(false);
    // });

    // wsManager.onSignals((data) => {
    //   console.log('Received signals:', data);
    //   setSignals(data.signals || []);
    //   setBtcMovement(data.btc_movement || null);
    // });

    // wsManager.onPrices((data) => {
    //   setPrices(data.data || {});
    // });

    // Connect to WebSocket
    // wsManager.connect();

    // Ping every 30 seconds to keep connection alive
    // const pingInterval = setInterval(() => {
    //   wsManager.sendPing();
    // }, 30000);

    // Cleanup on unmount
    // return () => {
    //   clearInterval(pingInterval);
    //   wsManager.disconnect();
    // };
  }, []);

  const handleTabChange = (event, newValue) => {
    setCurrentTab(newValue);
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
          </Toolbar>
          
          {/* Navigation Tabs */}
          <Tabs
            value={currentTab}
            onChange={handleTabChange}
            sx={{
              bgcolor: 'background.default',
              '& .MuiTabs-indicator': {
                bgcolor: 'primary.main',
              },
            }}
          >
            <Tab label="📊 Live Dashboard" />
            <Tab label="📥 Data Download" />
            <Tab label="🎓 Training Monitor" />
          </Tabs>
        </AppBar>

        {/* Main Content */}
        <Container maxWidth={false} sx={{ py: 4, px: 24 }}>
          {currentTab === 0 && (
            <Dashboard
              signals={signals}
              btcMovement={btcMovement}
              prices={prices}
              connected={connected}
            />
          )}
          {currentTab === 1 && <PairsMonitor onAddLog={addLog} />}
          {currentTab === 2 && <TrainingMonitor onAddLog={addLog} />}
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
