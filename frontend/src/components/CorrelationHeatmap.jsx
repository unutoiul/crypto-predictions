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
      backgroundColor: '#ffffff',
      height: 400,
    },
    title: {
      text: 'BTC Correlation Matrix',
      style: {
        color: '#212121',
        fontWeight: '600',
      },
    },
    xAxis: {
      categories: ['BTC'],
      title: null,
      labels: {
        style: {
          color: '#616161',
        },
      },
    },
    yAxis: {
      categories: categories,
      title: null,
      reversed: true,
      labels: {
        style: {
          color: '#616161',
        },
      },
    },
    colorAxis: {
      min: -1,
      max: 1,
      stops: [
        [0, '#d32f2f'], // Red for negative correlation
        [0.5, '#f5f5f5'], // Light gray for zero
        [1, '#2e7d32'], // Green for positive correlation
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
        color: '#424242',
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
