import { useState, useEffect } from 'react';
import {
  Box,
  Card,
  CardContent,
  Typography,
  Button,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  CircularProgress,
  Chip,
} from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import DeleteIcon from '@mui/icons-material/Delete';
import IconButton from '@mui/material/IconButton';

function DownloadedData({ onAddLog, refreshTrigger }) {
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(false);
  const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

  const fetchFiles = async () => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE}/api/data/list`);
      if (response.ok) {
        const data = await response.json();
        setFiles(data.files || []);
        if (onAddLog) onAddLog(`Loaded ${data.files?.length || 0} downloaded data files`, 'info');
      }
    } catch (error) {
      console.error('Error fetching files:', error);
      if (onAddLog) onAddLog('Error loading downloaded files: ' + error.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleDelete = async (filename) => {
    try {
      const response = await fetch(`${API_BASE}/api/data/delete/${filename}`, { method: 'DELETE' });
      if (response.ok) {
        if (onAddLog) onAddLog(`Deleted ${filename}`, 'success');
        fetchFiles();
      }
    } catch (error) {
      console.error('Error deleting file:', error);
      if (onAddLog) onAddLog('Error deleting file: ' + error.message, 'error');
    }
  };

  useEffect(() => {
    fetchFiles();
  }, []);

  // Refresh when refreshTrigger changes
  useEffect(() => {
    if (refreshTrigger > 0) {
      fetchFiles();
    }
  }, [refreshTrigger]);

  const formatDate = (isoString) => {
    if (!isoString) return 'N/A';
    const date = new Date(isoString);
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  };

  const formatDateTime = (isoString) => {
    if (!isoString) return 'N/A';
    const date = new Date(isoString);
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    const hours = String(date.getHours()).padStart(2, '0');
    const mins = String(date.getMinutes()).padStart(2, '0');
    return `${year}-${month}-${day} ${hours}:${mins}`;
  };

  return (
    <Card elevation={3} sx={{ mt: 2 }}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h6">📁 Downloaded Data Files</Typography>
          <Button variant="outlined" startIcon={<RefreshIcon />} onClick={fetchFiles} disabled={loading}>Refresh</Button>
        </Box>

        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}>
            <CircularProgress />
          </Box>
        ) : files.length === 0 ? (
          <Typography color="text.secondary" sx={{ textAlign: 'center', py: 3 }}>
            No downloaded data yet.
          </Typography>
        ) : (
          <TableContainer sx={{ maxHeight: 400 }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell><strong>Pair</strong></TableCell>
                  <TableCell><strong>Interval</strong></TableCell>
                  <TableCell><strong>Date Range</strong></TableCell>
                  <TableCell><strong>Candles</strong></TableCell>
                  <TableCell><strong>Size</strong></TableCell>
                  <TableCell><strong>Downloaded</strong></TableCell>
                  <TableCell align="right"><strong>Actions</strong></TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {files.map((file, index) => (
                  <TableRow key={index} hover>
                    <TableCell>
                      <Chip label={file.binance_symbol || file.pair || `${file.symbol}USDT`} size="small" color="primary" variant="outlined" />
                    </TableCell>
                    <TableCell>
                      <Chip label={file.interval} size="small" variant="outlined" />
                    </TableCell>
                    <TableCell>
                      <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                        {formatDate(file.start_date)} → {formatDate(file.end_date)}
                      </Typography>
                    </TableCell>
                    <TableCell>{file.candle_count?.toLocaleString()}</TableCell>
                    <TableCell>{file.size_kb} KB</TableCell>
                    <TableCell>
                      <Typography variant="caption" color="text.secondary">
                        {formatDateTime(file.downloaded_at)}
                      </Typography>
                    </TableCell>
                    <TableCell align="right">
                      <IconButton size="small" onClick={() => handleDelete(file.filename)} color="error">
                        <DeleteIcon fontSize="small" />
                      </IconButton>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
          Total: {files.length} file(s)
        </Typography>
      </CardContent>
    </Card>
  );
}

export default DownloadedData;
