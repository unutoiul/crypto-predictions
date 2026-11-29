import { Alert, Box, Grid, TableCell, TableRow, Typography } from '@mui/material';
import { coinColors, xyOptions } from '../../theme/charts';
import { num, pct, thr } from '../../utils/format';
import { mean } from '../../utils/runStats';
import Chart from '../common/Chart';
import DataTable from '../common/DataTable';
import SectionTitle from '../common/SectionTitle';
import { TileRow } from '../backtest/resultParts';

const score = (v) => v.toFixed(3);

/** Model quality fold by fold: in a walk-forward run the models are retrained before every test period. */
function FoldModels({ wf }) {
  const folds = wf.folds.filter((fold) => fold.model);
  if (folds.length === 0) {
    return (
      <Alert severity="info">
        This walk-forward run was made with an earlier engine version, which kept only the trading results of each
        fold. Run it again to see how the retrained models scored from fold to fold.
      </Alert>
    );
  }
  const order = Object.keys(folds[0].model);
  const colors = coinColors(order);
  const labels = folds.map((fold) => fold.oos_start);
  const lines = (kind) => order.map((symbol) => ({
    name: symbol, color: colors[symbol], markers: true,
    points: folds.map((fold) => fold.model[symbol]?.[kind]?.auc ?? null),
  }));
  const across = (fold, kind, key) => mean(order.map((s) => fold.model[s]?.[kind]?.[key]));
  const overall = (kind, key) => mean(folds.map((fold) => across(fold, kind, key)));
  const aucs = folds.map((fold) => across(fold, 'entry', 'auc'));

  const tiles = [
    { label: 'Entry model AUC', value: num(overall('entry', 'auc'), 3), note: `mean of ${folds.length} folds; 0.5 is a coin flip` },
    { label: 'Hold model AUC', value: num(overall('hold', 'auc'), 3), note: `mean of ${folds.length} folds` },
    { label: 'Weakest fold', value: num(Math.min(...aucs), 3), note: `entry AUC, test from ${labels[aucs.indexOf(Math.min(...aucs))]}` },
    { label: 'Strongest fold', value: num(Math.max(...aucs), 3), note: `entry AUC, test from ${labels[aucs.indexOf(Math.max(...aucs))]}` },
    { label: 'Entry picks that came true', value: pct(overall('entry', 'precision'), 0, false),
      note: `${pct(overall('entry', 'base_rate'), 0, false)} of all minutes beat the threshold` },
    { label: 'Minutes the entry model picks', value: pct(overall('entry', 'predicted_rate'), 0, false), note: 'it stays out of the rest' },
  ];
  // the axis starts at 0.5, the score of a coin flip, so the height of a line is the model's skill
  const axis = { x: { title: 'Test period from' }, y: { title: 'AUC', format: score, min: 0.5 } };

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        Before each test period the models are trained afresh on the {wf.train_days} days before it, then scored on
        the {wf.test_days} days they have not seen. A model that only fitted one stretch of the market would score
        well in some folds and near 0.5 in others.
      </Typography>
      <TileRow tiles={tiles} />
      <Grid container spacing={3}>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Entry model, fold by fold" note="AUC on each test period, one line per coin. The axis starts at 0.5, a coin flip." />
          <Chart options={xyOptions({ series: lines('entry'), categories: labels, ...axis })} />
        </Grid>
        <Grid item xs={12} lg={6}>
          <SectionTitle title="Hold model, fold by fold" note="AUC on each test period, one line per coin. The axis starts at 0.5, a coin flip." />
          <Chart options={xyOptions({ series: lines('hold'), categories: labels, ...axis })} />
        </Grid>
      </Grid>
      <SectionTitle title="Per fold" note="Mean of the small caps." />
      <DataTable
        columns={['Fold', { label: 'Test from', align: 'left' }, 'Thresholds', 'Entry AUC', 'Entry picks right',
          'All minutes (entry)', 'Entry picks', 'Hold AUC', 'Hold picks right', 'Hold picks']}
      >
        {folds.map((fold) => (
          <TableRow key={fold.index} hover>
            <TableCell>{fold.index}</TableCell>
            <TableCell>{fold.oos_start}</TableCell>
            <TableCell align="right">{thr(fold.best.entry)} / {thr(fold.best.hold)}</TableCell>
            <TableCell align="right">{num(across(fold, 'entry', 'auc'), 3)}</TableCell>
            <TableCell align="right">{pct(across(fold, 'entry', 'precision'), 0, false)}</TableCell>
            <TableCell align="right">{pct(across(fold, 'entry', 'base_rate'), 0, false)}</TableCell>
            <TableCell align="right">{pct(across(fold, 'entry', 'predicted_rate'), 0, false)}</TableCell>
            <TableCell align="right">{num(across(fold, 'hold', 'auc'), 3)}</TableCell>
            <TableCell align="right">{pct(across(fold, 'hold', 'precision'), 0, false)}</TableCell>
            <TableCell align="right">{pct(across(fold, 'hold', 'predicted_rate'), 0, false)}</TableCell>
          </TableRow>
        ))}
      </DataTable>
    </Box>
  );
}

export default FoldModels;
