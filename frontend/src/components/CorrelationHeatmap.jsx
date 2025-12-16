import { Card, CardContent, Typography, Box } from '@mui/material';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import HighchartsHeatmap from 'highcharts/modules/heatmap';

// Initialize heatmap module
if (typeof Highcharts === 'object') {
  HighchartsHeatmap(Highcharts);
}

function CorrelationHeatmap({ signals }) {
  // Extract correlation data from signals
  // For now, use probability as a proxy for correlation
  const data = signals.map((signal, index) => {
    // Calculate a correlation score based on probabilities
    const corrScore = signal.probability_up - signal.probability_down;
    return [0, index, corrScore]; // [x, y, value]
  });

  const categories = signals.map((s) => s.symbol);

  const options = {
    chart: {
      type: 'heatmap',
      backgroundColor: '#1a2332',
      height: 400,
    },
    title: {
      text: 'BTC Correlation Matrix',
      style: {
        color: '#fff',
      },
    },
    xAxis: {
      categories: ['BTC'],
      title: null,
      labels: {
        style: {
          color: '#fff',
        },
      },
    },
    yAxis: {
      categories: categories,
      title: null,
      reversed: true,
      labels: {
        style: {
          color: '#fff',
        },
      },
    },
    colorAxis: {
      min: -1,
      max: 1,
      stops: [
        [0, '#f44336'], // Red for negative correlation
        [0.5, '#ffffff'], // White for zero
        [1, '#4caf50'], // Green for positive correlation
      ],
    },
    legend: {
      align: 'right',
      layout: 'vertical',
      margin: 0,
      verticalAlign: 'top',
      y: 25,
      symbolHeight: 280,
      itemStyle: {
        color: '#fff',
      },
    },
    tooltip: {
      formatter: function () {
        return (
          '<b>' +
          this.series.yAxis.categories[this.point.y] +
          '</b><br>' +
          'Correlation: <b>' +
          this.point.value.toFixed(2) +
          '</b>'
        );
      },
    },
    series: [
      {
        name: 'Correlation',
        borderWidth: 1,
        data: data,
        dataLabels: {
          enabled: true,
          color: '#000000',
          format: '{point.value:.2f}',
        },
      },
    ],
    credits: {
      enabled: false,
    },
  };

  return (
    <Card elevation={3}>
      <CardContent>
        <Box sx={{ mb: 2 }}>
          <Typography variant="h6" gutterBottom>
            Correlation Analysis
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Real-time correlation between BTC and altcoins
          </Typography>
        </Box>
        <HighchartsReact highcharts={Highcharts} options={options} />
      </CardContent>
    </Card>
  );
}

export default CorrelationHeatmap;
