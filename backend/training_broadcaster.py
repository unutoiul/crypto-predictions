"""
Training status broadcaster
Streams real-time training progress to WebSocket clients
"""
import asyncio
import logging
from typing import List, Dict
from fastapi import WebSocket

logger = logging.getLogger(__name__)

class TrainingBroadcaster:
    """Broadcasts training status to connected WebSocket clients"""
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self.training_status = {
            'phase': 'Idle',
            'progress': 0,
            'current_coin': None,
            'completed_coins': [],
            'models': [],
            'logs': []
        }
    
    async def connect(self, websocket: WebSocket):
        """Register a new WebSocket connection"""
        await websocket.accept()
        self.active_connections.append(websocket)
        
        # Send current status immediately
        await websocket.send_json({
            'type': 'status_update',
            'data': self.training_status
        })
        
        logger.info(f"Training monitor client connected. Total: {len(self.active_connections)}")
    
    def disconnect(self, websocket: WebSocket):
        """Remove a WebSocket connection"""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(f"Training monitor client disconnected. Remaining: {len(self.active_connections)}")
    
    async def broadcast(self, message: Dict):
        """Broadcast message to all connected clients"""
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"Error broadcasting to client: {e}")
                disconnected.append(connection)
        
        # Remove disconnected clients
        for conn in disconnected:
            self.disconnect(conn)
    
    async def update_status(self, updates: Dict):
        """Update training status and broadcast"""
        self.training_status.update(updates)
        await self.broadcast({
            'type': 'status_update',
            'data': self.training_status
        })
    
    async def add_log(self, message: str, level: str = 'info'):
        """Add a log message and broadcast"""
        from datetime import datetime
        
        log_entry = {
            'timestamp': datetime.now().strftime('%H:%M:%S'),
            'message': message,
            'level': level  # 'info', 'success', 'warning', 'error'
        }
        
        self.training_status['logs'].append(log_entry)
        
        # Keep only last 100 logs
        if len(self.training_status['logs']) > 100:
            self.training_status['logs'] = self.training_status['logs'][-100:]
        
        await self.broadcast({
            'type': 'log',
            'data': log_entry
        })
    
    async def update_phase(self, phase: str):
        """Update current training phase"""
        await self.add_log(f"Phase: {phase}", 'info')
        await self.update_status({'phase': phase})
    
    async def update_progress(self, progress: int):
        """Update progress percentage"""
        await self.update_status({'progress': progress})
    
    async def start_coin(self, coin: str):
        """Mark start of training a coin"""
        await self.add_log(f"Starting {coin}...", 'info')
        await self.update_status({'current_coin': coin})
    
    async def complete_coin(self, coin: str, metrics: Dict):
        """Mark completion of a coin's training"""
        completed = self.training_status['completed_coins']
        completed.append(coin)
        
        models = self.training_status['models']
        models.append({
            'symbol': coin,
            'direction_accuracy': metrics.get('direction_accuracy', 0),
            'fake_breakout_f1': metrics.get('fake_breakout_f1', 0)
        })
        
        await self.add_log(
            f"✓ {coin} complete! Accuracy: {metrics.get('direction_accuracy', 0):.1%}",
            'success'
        )
        
        await self.update_status({
            'completed_coins': completed,
            'models': models,
            'current_coin': None
        })

# Global instance
_broadcaster = None

def get_training_broadcaster() -> TrainingBroadcaster:
    """Get the singleton training broadcaster"""
    global _broadcaster
    if _broadcaster is None:
        _broadcaster = TrainingBroadcaster()
    return _broadcaster
