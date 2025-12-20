/**
 * Chart data service
 * Fetches and manages historical OHLCV data for charts
 */
import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export const chartDataService = {
  /**
   * Fetch historical chart data for a symbol
   * @param {string} symbol - Trading pair (e.g., 'ETH', 'BTC')
   * @param {number} limit - Number of candles to fetch (default 100)
   * @returns {Promise} Chart data with OHLCV candles
   */
  async getChartData(symbol, limit = 100) {
    try {
      const response = await axios.get(`${API_BASE_URL}/api/chart/${symbol}`, {
        params: { limit }
      });
      return response.data;
    } catch (error) {
      console.error(`Error fetching chart data for ${symbol}:`, error);
      return { symbol, candles: [], count: 0 };
    }
  },

  /**
   * Fetch chart data for multiple symbols
   * @param {string[]} symbols - Array of trading pairs
   * @param {number} limit - Number of candles per symbol
   * @returns {Promise} Object mapping symbols to their chart data
   */
  async getMultipleCharts(symbols, limit = 100) {
    try {
      const promises = symbols.map(symbol => this.getChartData(symbol, limit));
      const results = await Promise.all(promises);
      
      // Convert array to object keyed by symbol
      const chartData = {};
      results.forEach(result => {
        if (result.candles && result.candles.length > 0) {
          chartData[result.symbol] = result.candles;
        }
      });
      
      return chartData;
    } catch (error) {
      console.error('Error fetching multiple chart data:', error);
      return {};
    }
  },

  /**
   * Get statistics about cached chart data
   * @returns {Promise} Stats object
   */
  async getStats() {
    try {
      const response = await axios.get(`${API_BASE_URL}/api/chart/stats`);
      return response.data;
    } catch (error) {
      console.error('Error fetching chart stats:', error);
      return null;
    }
  }
};

export default chartDataService;
