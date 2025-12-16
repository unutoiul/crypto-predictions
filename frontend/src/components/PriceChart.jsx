import { Card, CardContent, Typography, Box, ToggleButtonGroup, ToggleButton } from '@mui/material';
import { useState, useEffect } from 'react';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';

function PriceChart({ symbol, priceHistory, signals }) {
  const [timeframe, setTimeframe] = useState('1m'); // '1m', '5m', '15m'

  // Prepare chart data
  const chartData = priceHistory.map((point) => [point.timestamp, point.price]);

  // Prepare signal markers (annotations)
  const  annotations = signals
    .filter((sig) => sig.symbol === symbol)
    .map((sig) => {
      // Determine color based on fake breakout probability
      let color = '#4caf50'; // Green - genuine
      if (sig.fake_breakout_probability > 0.5) {
        color = '#f44336'; // Red - high fake probability
      } else if (sig.fake_breakout_probability > 0.2) {
        color = '#ff9800'; // Orange - medium fake probability
      }

      const text =
        sig.breakout_type === 'bull_trap'
          ? 'Bull Trap'
          : sig.breakout_type === 'bear_trap'
          ? 'Bear Trap'
          : sig.signal;

      return {
        point: {
          x: sig.timestamp * 1000,
          y: sig.current_price,
          marker: {
            fillColor: color,
            lineColor: color,
            lineWidth: 2,
            radius: 6,
          },
        },
        text: text,
      };
    });

  const options = {
    chart: {
      type: 'line',
      backgroundColor: '#1a2332',
      height: 400,
      zoomType: 'x',
    },
    title: {
      text: `${symbol} Price Chart`,
      style: {
        color: '#fff',
      },
    },
    xAxis: {
      type: 'datetime',
      title: {
        text: 'Time',
        style: {
          color: '#fff',
        },
      },
      labels: {
        style: {
          color: '#fff',
        },
      },
    },
    yAxis: {
      title: {
        text: 'Price (USDT)',
        style: {
          color: '#fff',
        },
      },
      labels: {
        style: {
          color: '#fff',
        },
      },
    },
    tooltip: {
      shared: true,
      formatter: function () {
        let tooltip = '<b>' + Highcharts.dateFormat('%Y-%m-%d %H:%M:%S', this.x) + '</b><br/>';
        this.points.forEach((point) => {
          tooltip += point.series.name + ': <b>$' + point.y.toFixed(2) + '</b><br/>';
        });
        return tooltip;
      },
    },
    plotOptions: {
      line: {
        lineWidth: 2,
        marker: {
          enabled: false,
        },
      },
    },
    series: [
      {
        name: symbol,
        data: chartData,
        color: '#4caf50',
      },
    ],
    credits: {
      enabled: false,
    },
    legend: {
      itemStyle: {
        color: '#fff',
      },
    },
  };

  return (
    <Card elevation={3}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h6">{symbol} Chart</Typography>
          <ToggleButtonGroup
            value={timeframe}
            exclusive
            onChange={(e, value) => value && setTimeframe(value)}
            size="small"
          >
            <ToggleButton value="1m">1m</ToggleButton>
            <ToggleButton value="5m">5m</ToggleButton>
            <ToggleButton value="15m">15m</ToggleButton>
          </ToggleButtonGroup>
        </Box>
        <HighchartsReact highcharts={Highcharts} options={options} />
      </CardContent>
    </Card>
  );
}

export default PriceChart;
