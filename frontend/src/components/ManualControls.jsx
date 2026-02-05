import React from 'react';
import { Box, Grid, FormControl, InputLabel, Select, MenuItem, Checkbox, ListItemText, TextField, Button, Typography } from '@mui/material';

function ManualControls({
  selectedCoins,
  setSelectedCoins,
  coinOptions,
  intervalMinutes,
  setIntervalMinutes,
  handleDownload,
  handleTrain,
  downloadStatus,
  trainStatus,
}) {
  return (
    <Box sx={{ p: 1 }}>
      <Grid container spacing={2} alignItems="center">
          {/* Coin selection */}
          <Grid item xs={12} md={3}>
            <FormControl fullWidth size="small">
              <InputLabel id="coin-select-label">Coins</InputLabel>
              <Select
                labelId="coin-select-label"
                multiple
                value={selectedCoins}
                label="Coins"
                onChange={e => setSelectedCoins(e.target.value)}
                renderValue={selected => selected.join(', ')}
              >
                {coinOptions.map(c => (
                  <MenuItem key={c} value={c}>
                    <Checkbox checked={selectedCoins.indexOf(c) > -1} />
                    <ListItemText primary={c} />
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>
          {/* Interval */}
          <Grid item xs={12} md={3}>
            <TextField
              label="Interval (min)"
              type="number"
              size="small"
              fullWidth
              value={intervalMinutes}
              onChange={e => setIntervalMinutes(parseInt(e.target.value) || 1)}
              inputProps={{ min: 1 }}
            />
          </Grid>
          {/* Download Button */}
          <Grid item xs={12} md={3}>
            <Button variant="contained" color="primary" onClick={handleDownload} fullWidth>Download Data</Button>
            <Typography variant="caption" display="block" sx={{ mt: 0.5 }}>{downloadStatus}</Typography>
          </Grid>
          {/* Train Button */}
          <Grid item xs={12} md={3}>
            <Button variant="contained" color="secondary" onClick={handleTrain} fullWidth>Train Model</Button>
            <Typography variant="caption" display="block" sx={{ mt: 0.5 }}>{trainStatus}</Typography>
          </Grid>
      </Grid>
    </Box>
  );
}

export default ManualControls;
