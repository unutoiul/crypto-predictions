import React from 'react';
import { Card, CardContent } from '@mui/material';
import HighchartsReact from 'highcharts-react-official';

function ModelChart({ options }) {
  return (
    <Card elevation={3}>
      <CardContent>
        <HighchartsReact highcharts={require('highcharts')} options={options} />
      </CardContent>
    </Card>
  );
}

export default ModelChart;
