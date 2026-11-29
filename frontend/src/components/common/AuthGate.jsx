import { useCallback, useEffect, useState } from 'react';
import { ThemeProvider } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { Alert, Box, Button, Paper, TextField, Typography } from '@mui/material';
import { theme } from '../../theme/theme';
import api, { AUTH_REQUIRED_EVENT } from '../../services/api';

/** Shows the app only once the backend accepts us. A backend without a password lets everyone in. */
function AuthGate({ children }) {
  const [state, setState] = useState('checking'); // checking | locked | open
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const check = useCallback(async () => {
    try {
      const status = await api.authStatus();
      setState(status.authenticated ? 'open' : 'locked');
    } catch (e) {
      // Backend unreachable: show the app, which reports the connection. A later 401 locks it again.
      setState('open');
    }
  }, []);

  useEffect(() => {
    const lock = () => setState('locked');
    window.addEventListener(AUTH_REQUIRED_EVENT, lock);
    check();
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, lock);
  }, [check]);

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api.login(password);
      setPassword('');
      setState('open');
    } catch (e) {
      setError(e.status ? e.message : 'Cannot reach the backend. Try again in a moment.');
    } finally {
      setBusy(false);
    }
  };

  if (state === 'open') return children;

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {state === 'locked' && (
        <Box sx={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', p: 2 }}>
          <Paper component="form" variant="outlined" onSubmit={submit} sx={{ p: 4, width: '100%', maxWidth: 360 }}>
            <Typography variant="h6" component="h1" gutterBottom>Crypto Correlation System</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>Enter the password to continue.</Typography>
            <TextField type="password" label="Password" value={password} fullWidth autoFocus size="small"
              autoComplete="current-password" onChange={(e) => setPassword(e.target.value)} />
            {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
            <Button type="submit" variant="contained" fullWidth disabled={busy || !password} sx={{ mt: 2 }}>
              {busy ? 'Signing in…' : 'Sign in'}
            </Button>
          </Paper>
        </Box>
      )}
    </ThemeProvider>
  );
}

export default AuthGate;
