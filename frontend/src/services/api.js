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
    const wsUrl = `${WS_BASE_URL}/ws/signals`;
    
    this.ws = new WebSocket(wsUrl);
    
    this.ws.onopen = () => {
      console.log('WebSocket connected');
      this.callbacks.onConnect.forEach(cb => cb());
    };
    
    this.ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        
        if (data.type === 'signals') {
          this.callbacks.onSignals.forEach(cb => cb(data));
        } else if (data.type === 'prices') {
          this.callbacks.onPrices.forEach(cb => cb(data));
        } else if (data.type === 'connected') {
          console.log('Connected to signal stream:', data.message);
        }
      } catch (error) {
        console.error('Error parsing WebSocket message:', error);
      }
    };
    
    this.ws.onerror = (error) => {
      console.error('WebSocket error:', error);
    };
    
    this.ws.onclose = () => {
      console.log('WebSocket disconnected');
      this.callbacks.onDisconnect.forEach(cb => cb());
      
      // Attempt to reconnect after 5 seconds
      setTimeout(() => {
        console.log('Attempting to reconnect...');
        this.connect();
      }, 5000);
    };
  }

  disconnect() {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  onSignals(callback) {
    this.callbacks.onSignals.push(callback);
  }

  onPrices(callback) {
    this.callbacks.onPrices.push(callback);
  }

  onConnect(callback) {
    this.callbacks.onConnect.push(callback);
  }

  onDisconnect(callback) {
    this.callbacks.onDisconnect.push(callback);
  }

  // Send ping to keep connection alive
  sendPing() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send('ping');
    }
  }
}

export default apiService;
