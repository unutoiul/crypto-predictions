# Real-Time Cryptocurrency Correlation System

A machine learning system that monitors Bitcoin (BTC) price movements in real-time and immediately predicts the probability that altcoins will follow BTC's direction (up or down). When BTC moves, the system provides instant signals showing which altcoins are likely to move and in which direction, with confidence percentages.

---

## UI Design Mockups

### Dashboard Overview

![Dashboard showing BTC indicator and multiple signal cards with probability bars](C:/Users/lucas/.gemini/antigravity/brain/e853956f-5ebc-406c-ae81-faa75406a7b7/crypto_dashboard_mockup_1765881497828.png)

**Main Dashboard Features:**

- Large BTC price indicator at top (BTC/USDT $43,250.00 +2.3%)
- Grid layout with signal cards for each altcoin
- Dark theme using Material-UI (#0a1929 background)
- Real-time updates with smooth animations
- Professional crypto trading aesthetic

### Signal Card with Fake Breakout Detection

![Signal card showing ETH with probability bars and fake breakout warning](C:/Users/lucas/.gemini/antigravity/brain/e853956f-5ebc-406c-ae81-faa75406a7b7/signal_card_with_breakout_1765881831106.png)

**Signal Card Features:**

- Coin symbol and current price
- Probability bars: UP 73% (green), DOWN 18% (red)
- Large BUY/SELL/HOLD badge with icon
- **⚠️ Fake Breakout Risk indicator** (25% shown in amber/orange)
- Confidence rating (4 stars)
- Expected movement (+0.3%)
- Timestamp (Signal 2s ago)

---

## User Review Required

> [!IMPORTANT] > **Real-Time Approach**: This system focuses on **immediate correlation signals** (response time: 100-500ms) when BTC moves. The approach:
>
> - **Machine Learning Models**: Lightweight models (Random Forest, Gradient Boosting) trained on historical correlation patterns
> - **Statistical Correlation**: Rolling correlation coefficients updated every second
> - **Pattern Recognition**: Detect BTC movement patterns and match with historical outcomes
> - **Probability Scoring**: Each altcoin gets a % chance of going up/down when BTC moves
> - **Fake Breakout Detection**: Identify when a price movement is likely a fake breakout (bull/bear trap) that will reverse
>
> This is NOT long-term price prediction - it's about capturing immediate follow-through movements and avoiding false signals.

> [!IMPORTANT] > **Altcoins to Track**: The system will support multiple altcoins. Suggested list (top 20 by market cap):
>
> - **Major**: ETH, BNB, XRP, ADA, SOL, DOGE
> - **DeFi**: AVAX, MATIC, LINK, UNI
> - **Others**: DOT, SHIB, LTC, ATOM, etc.
>
> Please specify which coins you want, or I'll implement support for the top 20 altcoins by default.

> [!WARNING] > **Data Source**: Using **Binance WebSocket API** for real-time streaming (updates every 100ms-1s). This provides:
>
> - Real-time price ticks
> - No rate limits for WebSocket
> - Free access (no API key required)
> - Low latency
>
> Alternative: CoinGecko (but slower updates, 10-60 second delay). Binance is recommended for real-time trading signals.

## Proposed Changes

### Backend (Python) - ML & API

#### [NEW] [requirements.txt](file:///c:/projects/crypto-predictions/backend/requirements.txt)

Python dependencies including:

- `scikit-learn` - Lightweight ML models (Random Forest, Gradient Boosting)
- `xgboost` / `lightgbm` - Fast gradient boosting for real-time predictions
- `pandas` / `numpy` - Fast data manipulation
- `websocket-client` / `python-binance` - Real-time WebSocket streaming
- `fastapi` / `uvicorn` - REST API framework with WebSocket support
- `joblib` - Model serialization
- `scipy` - Statistical correlation analysis
- `redis` - Optional: Cache for ultra-fast lookups

---

#### [NEW] [stream_manager.py](file:///c:/projects/crypto-predictions/backend/stream_manager.py)

Real-time price streaming via WebSocket:

- **WebSocket connections** to Binance for BTC and all altcoins
- **Price buffer**: Store last 100-1000 price ticks in memory
- **Change detection**: Detect when BTC moves (e.g., >0.1% in 10 seconds)
- **Event triggers**: Trigger prediction when BTC movement detected
- **Historical data collection** (for model training): Download past 30-90 days of minute-level data

---

#### [NEW] [correlation_analyzer.py](file:///c:/projects/crypto-predictions/backend/correlation_analyzer.py)

Real-time correlation analysis:

- **Rolling correlation**: 1-min, 5-min, 15-min correlation between BTC and altcoins
- **BTC movement patterns**: Classify BTC movements (sharp spike, gradual rise, dump, etc.)
- **Breakout detection**: Identify when price breaks resistance/support levels
- **Fake breakout identification**: Pattern matching to detect bull/bear traps
  - Volume analysis (low volume = likely fake)
  - Speed of reversal
  - Historical pattern matching
- **Historical pattern matching**: When BTC moves X%, what did altcoin Y do in next 10-60 seconds?
- **Features for ML**:
  - Current correlation coefficient
  - BTC % change magnitude
  - BTC movement velocity (rate of change)
  - Altcoin recent volatility
  - Time of day, market volume
  - Breakout strength indicators
  - Volume profile
- **Real-time feature extraction**: Extract features from live stream in <50ms

---

#### [NEW] [feature_engineering.py](file:///c:/projects/crypto-predictions/backend/feature_engineering.py)

Feature creation for ML models:

- **Correlation features**: Rolling correlation between BTC and each altcoin
- **Technical indicators**: RSI, MACD, Bollinger Bands, Moving Averages
- **Price change features**: Percentage changes, volatility, momentum
- **Lagged features**: Previous N periods of price data
- Feature normalization/scaling

---

#### [NEW] [model_trainer.py](file:///c:/projects/crypto-predictions/backend/model_trainer.py)

Lightweight ML model training:

- **Model type**: Random Forest or XGBoost (inference time: <10ms per prediction)
- **Primary target**: Predict if altcoin will go UP, DOWN, or NEUTRAL in next 10-60 seconds after BTC moves
- **Secondary target**: Predict if movement is a FAKE BREAKOUT (will reverse within 1-5 minutes)
- **Training data**: Historical instances where BTC moved significantly
- **Output**:
  ```python
  {
    "direction": [P(up), P(down), P(neutral)],
    "fake_breakout_probability": 0.0-1.0,  # 0=real breakout, 1=fake
    "breakout_type": "bull_trap" | "bear_trap" | "genuine"
  }
  ```
- **Model evaluation**:
  - Directional accuracy (did we predict the right direction?)
  - Fake breakout detection accuracy (F1-score)
  - Confidence calibration (when we say 80% up, is it actually 80%?)
  - Profitability simulation (backtest on historical data)
- **Export**: One `.pkl` model file per altcoin

---

#### [NEW] [signal_generator.py](file:///c:/projects/crypto-predictions/backend/signal_generator.py)

Real-time signal generation engine:

- **Trigger**: Detect when BTC moves (e.g., >0.1% in 10 seconds)
- **Feature extraction**: Extract real-time features from price buffer (<50ms)
- **Batch prediction**: Load all altcoin models and predict simultaneously (<100ms)
- **Output format** for each altcoin:
  ```python
  {
    "symbol": "ETH",
    "probability_up": 0.73,    # 73% chance to go up
    "probability_down": 0.18,  # 18% chance to go down
    "probability_neutral": 0.09,
    "fake_breakout_probability": 0.25,  # 25% chance this is a fake breakout
    "breakout_type": "genuine",  # or "bull_trap", "bear_trap"
    "confidence": "high",      # high/medium/low
    "expected_movement": "+0.2%",  # estimated magnitude
    "signal": "BUY"           # BUY/SELL/HOLD
  }
  ```
- **Performance**: Total latency from BTC movement to signal: <200ms

---

#### [NEW] [api/main.py](file:///c:/projects/crypto-predictions/backend/api/main.py)

FastAPI REST + WebSocket API:

- `GET /api/status` - System status and active coins
- `GET /api/correlations/current` - Current correlation coefficients for all altcoins
- `GET /api/signals/latest` - Latest signals for all coins (when BTC last moved)
- `GET /api/model/performance` - Model accuracy metrics per coin
- **`WebSocket /ws/signals`** - **Main endpoint**: Real-time stream of signals
  - Emits signal event every time BTC moves
  - Includes predictions for all altcoins instantly
  - Client receives updates in real-time (100-500ms latency)
- `WebSocket /ws/prices` - Raw price stream (for charts)

---

#### [NEW] [config.py](file:///c:/projects/crypto-predictions/backend/config.py)

Configuration management:

- List of tracked altcoins
- API keys (if needed)
- Model hyperparameters
- Data collection intervals
- API settings

---

### Frontend (React) - Dashboard

#### [NEW] [package.json](file:///c:/projects/crypto-predictions/frontend/package.json)

React application dependencies:

- `react` / `react-dom`
- `@mui/material` / `@mui/icons-material` - Material-UI components
- `@emotion/react` / `@emotion/styled` - MUI styling dependencies
- `highcharts` / `highcharts-react-official` - Advanced charts and visualizations
- `axios` - API requests
- `socket.io-client` - WebSocket for real-time updates (alternative: native WebSocket)
- `react-query` - Data fetching and caching

---

#### [NEW] [src/App.jsx](file:///c:/projects/crypto-predictions/frontend/src/App.jsx)

Main application component:

- **MUI ThemeProvider** setup with custom dark theme for crypto trading aesthetic
- Layout using MUI Box, Container, AppBar
- State management for predictions and prices
- WebSocket connection setup and management
- Real-time data updates distribution to child components
- Global MUI CssBaseline for consistent styling

---

#### [NEW] [src/components/Dashboard.jsx](file:///c:/projects/crypto-predictions/frontend/src/components/Dashboard.jsx)

Real-time signal dashboard using Material-UI:

- **BTC Movement Indicator**: Large MUI Card displaying current BTC price and % change with color indicators
- **Signal Grid**: MUI Grid layout with Cards for each altcoin showing:
  - Coin name, current price (Typography components)
  - Probability bars using MUI LinearProgress with custom colors (green for up, red for down)
  - Signal indicator using MUI Chip (BUY/SELL/HOLD badge with color coding)
  - Confidence level with MUI Rating or custom indicator
- **Live updates**: Automatically updates when new signals arrive via WebSocket
- **Sort/Filter controls**: MUI Select, ToggleButtonGroup for sorting and filtering
- **Theme**: Dark theme with MUI ThemeProvider for professional crypto trading aesthetic

---

#### [NEW] [src/components/PriceChart.jsx](file:///c:/projects/crypto-predictions/frontend/src/components/PriceChart.jsx)

Real-time price chart using Highcharts:

- **Chart type**: Line or candlestick chart showing price history
- **Real-time updates**: Dynamically updates as new prices arrive
- **BTC movement markers**: Vertical lines/annotations when BTC triggers a signal
- **Breakout indicators**:
  - **Green arrows** for genuine breakouts (low fake probability)
  - **Yellow/Orange arrows** for suspicious breakouts (medium fake probability)
  - **Red arrows** for likely fake breakouts (high fake probability)
  - Labels showing "Bull Trap" or "Bear Trap" when detected
- **Highcharts features**:
  - Smooth animations
  - Interactive tooltips with price, time, signal info, and fake breakout %
  - Zoom and pan capabilities
  - Responsive design
- **Multiple timeframes**: Toggle between 1-min, 5-min, 15-min intervals

---

#### [NEW] [src/components/CorrelationHeatmap.jsx](file:///c:/projects/crypto-predictions/frontend/src/components/CorrelationHeatmap.jsx)

Correlation matrix using Highcharts heatmap:

- **Highcharts heatmap** showing BTC correlation with each altcoin
- **Color gradient**: Deep red (negative correlation) → White (0) → Deep green (positive correlation)
- **Interactive**: Hover to see exact correlation coefficient
- **Real-time updates**: Correlation values update as market conditions change
- **MUI Card wrapper** with title and timestamp

---

#### [NEW] [src/components/SignalCard.jsx](file:///c:/projects/crypto-predictions/frontend/src/components/SignalCard.jsx)

Individual altcoin signal display using MUI:

- **MUI Card** with elevation and hover effects
- **Header**:
  - Coin symbol (Typography variant="h6")
  - Current price with color indicator (green/red based on change)
- **Probability display**:
  - Two MUI LinearProgress bars (one for UP%, one for DOWN%)
  - Custom colors: green (#4caf50) for up, red (#f44336) for down
  - Percentage text overlays (Typography)
- **Signal badge**: Large MUI Chip with icon (BUY=TrendingUp, SELL=TrendingDown, HOLD=RemoveCircle)
- **Fake Breakout Indicator**:
  - Warning badge with percentage (e.g., "⚠️ 25% Fake Breakout Risk")
  - Color-coded: <20% = green (safe), 20-50% = yellow/orange (caution), >50% = red (high risk)
  - Icon changes based on breakout type (bull trap ↑⚠️ or bear trap ↓⚠️)
- **Confidence meter**: MUI Rating stars or custom visual indicator
- **Expected move**: Typography showing estimated change ("+0.3%", "-0.5%")
- **Timestamp**: Typography variant="caption" - "Signal generated 2s ago"
- **Animation**: MUI Grow animation when new signal arrives

---

#### [NEW] [src/services/api.js](file:///c:/projects/crypto-predictions/frontend/src/services/api.js)

API client service:

- Axios instance configuration
- API endpoint wrappers
- Error handling
- WebSocket connection management

---

### Documentation & Scripts

#### [NEW] [README.md](file:///c:/projects/crypto-predictions/README.md)

Project documentation:

- Overview and features
- Installation instructions
- Usage guide
- API documentation
- Model training guide

---

#### [NEW] [train_models.py](file:///c:/projects/crypto-predictions/scripts/train_models.py)

Script to train models for all altcoins:

- Automated data collection
- Feature engineering
- Model training for each coin
- Model evaluation and export

---

## Verification Plan

### Automated Tests

**Backend Testing:**

```bash
# Test data collection
python -m pytest tests/test_data_collector.py

# Test feature engineering
python -m pytest tests/test_features.py

# Test predictor
python -m pytest tests/test_predictor.py
```

**API Testing:**

```bash
# Start API server
cd backend && uvicorn api.main:app --reload

# Test endpoints
curl http://localhost:8000/api/prices/current
curl http://localhost:8000/api/predictions/ETH
curl http://localhost:8000/api/correlations
```

**Frontend Testing:**

```bash
# Start React dev server
cd frontend && npm run dev

# Verify in browser at http://localhost:5173
```

### Manual Verification

1. **Data Collection**: Verify historical data is downloaded correctly for BTC and altcoins
2. **Model Training**: Train models and review evaluation metrics (MAE, RMSE)
3. **Predictions**: Compare predictions with actual price movements over time
4. **Frontend**:
   - Verify real-time price updates
   - Check prediction accuracy display
   - Test correlation heatmap interactivity
5. **End-to-End**: Monitor system for 24-48 hours to validate live predictions

---

## Architecture Overview

```mermaid
graph TB
    subgraph "Data Layer"
        A[Binance API] --> B[Data Collector]
        B --> C[Historical Data CSV/Parquet]
    end

    subgraph "ML Layer"
        C --> D[Feature Engineering]
        D --> E[Model Trainer]
        E --> F[Trained Models<br/>ETH.h5, BNB.h5, etc.]
    end

    subgraph "API Layer"
        F --> G[Predictor]
        A --> G
        G --> H[FastAPI Server]
        H --> I[REST Endpoints]
        H --> J[WebSocket]
    end

    subgraph "Frontend Layer"
        I --> K[React App]
        J --> K
        K --> L[Dashboard]
        K --> M[Price Charts]
        K --> N[Heatmap]
    end
```

---

## Technology Stack Summary

| Component                | Technology                         | Purpose                             |
| ------------------------ | ---------------------------------- | ----------------------------------- |
| **ML Framework**         | XGBoost / LightGBM / Random Forest | Fast inference (<10ms)              |
| **Data Processing**      | Pandas, NumPy                      | Real-time data manipulation         |
| **Correlation Analysis** | SciPy, NumPy                       | Statistical correlation             |
| **WebSocket Streaming**  | python-binance, websocket-client   | Real-time price feeds               |
| **Backend API**          | FastAPI                            | REST + WebSocket (low latency)      |
| **Model Format**         | Pickle (.pkl)                      | Fast model loading                  |
| **Caching**              | Redis (optional)                   | Ultra-fast data access              |
| **Frontend**             | React + Vite                       | Responsive UI framework             |
| **UI Components**        | Material-UI (MUI)                  | Professional, modern components     |
| **Charts**               | Highcharts                         | Advanced interactive visualizations |
| **Real-time Updates**    | Native WebSocket / Socket.io       | Sub-second latency                  |
| **Styling**              | MUI Theme + Emotion                | Consistent dark theme               |

---

## Real-Time Signal Flow

**When BTC moves >0.1% in 10 seconds:**

```
1. BTC Movement Detected (stream_manager.py)
   ↓ <10ms
2. Extract Features (correlation_analyzer.py)
   - Current correlation coefficients
   - BTC movement magnitude & velocity
   - Altcoin volatility
   ↓ <50ms
3. Batch Prediction (signal_generator.py)
   - Load all altcoin models from cache
   - Predict UP/DOWN/NEUTRAL probabilities
   ↓ <100ms
4. Broadcast via WebSocket (api/main.py)
   - Send signals to all connected clients
   ↓ <50ms
5. React Frontend Updates (Dashboard.jsx)
   - Animate signal cards
   - Show probability bars

Total Latency: 100-200ms from BTC movement to UI update
```

---

## Development Phases

1. **Phase 1**: Real-time WebSocket streaming setup (BTC + altcoins)
2. **Phase 2**: Correlation analysis and BTC movement detection
3. **Phase 3**: Historical data collection and feature engineering
4. **Phase 4**: ML model training and evaluation (per altcoin)
5. **Phase 5**: Signal generation API with WebSocket broadcasting
6. **Phase 6**: React frontend with live signal display
7. **Phase 7**: Performance optimization (<200ms end-to-end latency)
8. **Phase 8**: Testing and validation with live market data

---

## Platform Recommendation

**Binance** is recommended over Alpaca for this project:

| Feature         | Binance                                | Alpaca                            |
| --------------- | -------------------------------------- | --------------------------------- |
| Altcoin Support | 350+ cryptocurrencies                  | Only 5 (BTC, ETH, BCH, LTC, USDT) |
| Trading Fees    | 0.1% (0.075% with BNB)                 | 0% commission but wider spreads   |
| Real-time Data  | Excellent WebSocket API, 100ms updates | Limited crypto data               |
| Liquidity       | Highest in the world                   | Lower for crypto                  |
| API Quality     | Best for crypto                        | Better for stocks                 |

---

## Key Features

### ✅ Real-Time Correlation Signals

- Detect when BTC moves and predict altcoin follow-through
- Response time: 100-200ms from BTC movement to signal

### ✅ Fake Breakout Detection

- Identify bull traps and bear traps
- Probability-based risk assessment
- Visual warnings on charts and signal cards

### ✅ Machine Learning Models

- Lightweight Random Forest/XGBoost models
- Trained on historical correlation patterns
- <10ms inference time per prediction

### ✅ Professional UI

- Material-UI components with dark theme
- Highcharts for interactive visualizations
- Real-time WebSocket updates
- Mobile-responsive design
