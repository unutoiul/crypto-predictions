/**
 * API client service
 * Handles all API requests and WebSocket connections
 */
import axios from 'axios';
import io from 'socket.io-client';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';
const WS_BASE_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000';

// Axios instance
const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// API endpoints
export const apiService = {
  // Get system status
  getStatus: () => api.get('/api/status'),
  
  // Get current correlations
  getCurrentCorrelations: () => api.get('/api/correlations/current'),
  
  // Get latest signals
  getLatestSignals: () => api.get('/api/signals/latest'),
  
  // Get model performance
  getModelPerformance: () => api.get('/api/model/performance'),
  
  // Get current prices
  getCurrentPrices: () => api.get('/api/prices/current'),
};

// WebSocket connection manager
export class WebSocketManager {
  constructor() {
    this.ws = null;
    this.callbacks = {
      onSignals: [],
      onPrices: [],
      onConnect: [],
      onDisconnect: [],
    };
  }

  connect() {
    // WebSocket disabled - using REST API only
    console.log('WebSocket connection disabled - using REST API');
    return;
  }

  disconnect() {
    // WebSocket disabled
    return;
  }

  onSignals(callback) {
    // WebSocket disabled
  }

  onPrices(callback) {
    // WebSocket disabled
  }

  onConnect(callback) {
    // WebSocket disabled
  }

  onDisconnect(callback) {
    // WebSocket disabled
  }

  sendPing() {
    // WebSocket disabled
  }
}

export default apiService;
