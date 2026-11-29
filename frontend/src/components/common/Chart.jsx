import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';

/** A Highcharts chart. Build `options` with the helpers in theme/charts.js. */
function Chart({ options }) {
  return <HighchartsReact highcharts={Highcharts} options={options} />;
}

export default Chart;
