import { useState, useEffect } from 'react';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { Box, Container, AppBar, Toolbar, Typography, Tabs, Tab } from '@mui/material';
import Dashboard from './components/Dashboard';
import TrainingMonitor from './components/TrainingMonitor';
import { WebSocketManager } from './services/api';

// Create dark theme for crypto trading aesthetic
const darkTheme = createTheme({
  palette: {
    mode: 'dark',
    primary: {
      main: '#4caf50', // Green for UP
    },
    secondary: {
      main: '#f44336', // Red for DOWN
    },
    background: {
      default: '#0a1929',
      paper: '#1a2332',
    },
    warning: {
      main: '#ff9800', // Orange for caution
    },
  },
  typography: {
    fontFamily: '"Inter", "Roboto", "Helvetica", "Arial", sans-serif',
    h4: {
      fontWeight: 600,
    },
    h6: {
      fontWeight: 600,
    },
  },
  components: {
    MuiCard: {
      styleOverrides: {
        root: {
          backgroundImage: 'none',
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
  const [wsManager] = useState(() => new WebSocketManager());
  const [currentTab, setCurrentTab] = useState(0);

  useEffect(() => {
    // Setup WebSocket callbacks
    wsManager.onConnect(() => {
      console.log('Connected to WebSocket');
      setConnected(true);
    });

    wsManager.onDisconnect(() => {
      console.log('Disconnected from WebSocket');
      setConnected(false);
    });

    wsManager.onSignals((data) => {
      console.log('Received signals:', data);
      setSignals(data.signals || []);
      setBtcMovement(data.btc_movement || null);
    });

    wsManager.onPrices((data) => {
      setPrices(data.data || {});
    });

    // Connect to WebSocket
    wsManager.connect();

    // Ping every 30 seconds to keep connection alive
    const pingInterval = setInterval(() => {
      wsManager.sendPing();
    }, 30000);

    // Cleanup on unmount
    return () => {
      clearInterval(pingInterval);
      wsManager.disconnect();
    };
  }, [wsManager]);

  const handleTabChange = (event, newValue) => {
    setCurrentTab(newValue);
  };

  return (
    <ThemeProvider theme={darkTheme}>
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
                gap: 1,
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
            <Tab label="🎓 Training Monitor" />
          </Tabs>
        </AppBar>

        {/* Main Content */}
        <Container maxWidth={false} sx={{ py: 10, px: 24 }}>
          {currentTab === 0 && (
            <Dashboard
              signals={signals}
              btcMovement={btcMovement}
              prices={prices}
              connected={connected}
            />
          )}
          {currentTab === 1 && <TrainingMonitor />}
        </Container>
      </Box>
    </ThemeProvider>
  );
}

export default App;
