import { useState, useEffect } from 'react';
import { Button, Chip, IconButton, TableCell, TableRow, Typography } from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import DeleteIcon from '@mui/icons-material/Delete';
import api from '../../services/api';
import { localDate, localDateTime } from '../../utils/format';
import { explain } from '../../utils/termHelp';
import DataTable from '../common/DataTable';
import Loading from '../common/Loading';
import SectionCard from '../common/SectionCard';

const COLUMNS = [
  'Pair',
  { label: 'Interval' },
  { label: 'Date Range' },
  { label: 'Candles' },
  { label: 'Size' },
  { label: 'Downloaded' },
  { label: 'Actions', align: 'right', help: explain('Tools for this saved file.', 'The trash button deletes the file.') },
];

/** The CSV files saved on the backend. */
function DownloadedData({ onAddLog, refreshTrigger }) {
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(false);

  const log = (message, type = 'info') => onAddLog && onAddLog(message, type);

  const fetchFiles = async () => {
    setLoading(true);
    try {
      const data = await api.files();
      setFiles(data.files || []);
      log(`Loaded ${data.files?.length || 0} downloaded data files`);
    } catch (error) {
      console.error('Error fetching files:', error);
      log(`Error loading downloaded files: ${error.message}`, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleDelete = async (filename) => {
    try {
      await api.deleteFile(filename);
      log(`Deleted ${filename}`, 'success');
      fetchFiles();
    } catch (error) {
      console.error('Error deleting file:', error);
      log(`Error deleting file: ${error.message}`, 'error');
    }
  };

  // Load once, then again after each finished download.
  useEffect(() => {
    fetchFiles();
  }, [refreshTrigger]);

  return (
    <SectionCard
      title="Downloaded Data Files"
      actions={<Button variant="outlined" startIcon={<RefreshIcon />} onClick={fetchFiles} disabled={loading}>Refresh</Button>}
    >
      {loading ? (
        <Loading />
      ) : files.length === 0 ? (
        <Typography color="text.secondary" sx={{ textAlign: 'center', py: 3 }}>
          No downloaded data yet.
        </Typography>
      ) : (
        <DataTable columns={COLUMNS} maxHeight={400}>
          {files.map((file) => (
            <TableRow key={file.filename} hover>
              <TableCell>
                <Chip label={file.binance_symbol || file.pair || `${file.symbol}USDT`} size="small" color="primary" variant="outlined" />
              </TableCell>
              <TableCell><Chip label={file.interval} size="small" variant="outlined" /></TableCell>
              <TableCell>{localDate(file.start_date)} → {localDate(file.end_date)}</TableCell>
              <TableCell>{file.candle_count?.toLocaleString()}</TableCell>
              <TableCell>{file.size_kb} KB</TableCell>
              <TableCell>
                <Typography variant="caption" color="text.secondary">{localDateTime(file.downloaded_at)}</Typography>
              </TableCell>
              <TableCell align="right">
                <IconButton size="small" onClick={() => handleDelete(file.filename)} color="error" aria-label={`Delete ${file.filename}`}>
                  <DeleteIcon fontSize="small" />
                </IconButton>
              </TableCell>
            </TableRow>
          ))}
        </DataTable>
      )}
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
        Total: {files.length} file(s)
      </Typography>
    </SectionCard>
  );
}

export default DownloadedData;
