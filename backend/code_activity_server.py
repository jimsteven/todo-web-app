#!/usr/bin/env python3
"""
Code Activity Server - Tracks terminal/Amp activity for the "Code" timer.

Receives heartbeats from:
- Shell hooks (zsh/bash preexec/precmd)
- Amp activity detection

Broadcasts activity status to the web app via WebSocket.
"""

import asyncio
import json
import time
import subprocess
from datetime import datetime
from aiohttp import web
import aiohttp

# Configuration
WS_PORT = 8765
IDLE_THRESHOLD_MS = 60000  # 60 seconds

# State
last_activity_at = 0
was_active = False  # Track previous state for notifications
connected_clients: set[web.WebSocketResponse] = set()


def send_notification(title: str, message: str):
    """Send a macOS notification."""
    try:
        subprocess.run([
            'osascript', '-e',
            f'display notification "{message}" with title "{title}"'
        ], check=False, capture_output=True)
    except Exception:
        pass  # Silently fail if notification fails


async def heartbeat_handler(request):
    """HTTP endpoint to receive heartbeats from shell/Amp."""
    global last_activity_at, was_active
    
    # Check if we're transitioning from inactive to active
    now_ms = int(time.time() * 1000)
    is_currently_active = (now_ms - last_activity_at) < IDLE_THRESHOLD_MS
    
    if not is_currently_active and not was_active:
        # Starting fresh coding session
        send_notification("⌨️ Code Timer", "Coding session started")
    
    was_active = True
    last_activity_at = now_ms
    
    # Broadcast to all connected WebSocket clients
    message = json.dumps({
        "type": "activity",
        "lastActivityAt": last_activity_at
    })
    
    dead_clients = set()
    for ws in connected_clients:
        try:
            await ws.send_str(message)
        except Exception:
            dead_clients.add(ws)
    
    connected_clients.difference_update(dead_clients)
    
    return web.json_response({"ok": True, "lastActivityAt": last_activity_at})


async def status_handler(request):
    """HTTP endpoint to get current activity status (for polling fallback)."""
    return web.json_response({
        "lastActivityAt": last_activity_at,
        "idleThresholdMs": IDLE_THRESHOLD_MS,
        "isActive": (int(time.time() * 1000) - last_activity_at) < IDLE_THRESHOLD_MS,
        "connectedClients": len(connected_clients)
    })


async def websocket_handler(request):
    """WebSocket endpoint for real-time activity updates."""
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    
    connected_clients.add(ws)
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Client connected ({len(connected_clients)} total)")
    
    # Send current status immediately
    await ws.send_str(json.dumps({
        "type": "status",
        "lastActivityAt": last_activity_at,
        "idleThresholdMs": IDLE_THRESHOLD_MS,
        "connectedClients": len(connected_clients),
        "connected": True
    }))
    
    try:
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                data = json.loads(msg.data)
                if data.get("type") == "ping":
                    await ws.send_str(json.dumps({"type": "pong"}))
            elif msg.type == aiohttp.WSMsgType.ERROR:
                break
    finally:
        connected_clients.discard(ws)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Client disconnected ({len(connected_clients)} total)")
    
    return ws


async def periodic_status_broadcast():
    """Broadcast status every 10 seconds to keep clients updated."""
    global was_active
    
    while True:
        await asyncio.sleep(10)
        
        # Check for idle transition (active -> inactive)
        now_ms = int(time.time() * 1000)
        is_active = (now_ms - last_activity_at) < IDLE_THRESHOLD_MS
        
        if was_active and not is_active:
            send_notification("⏸️ Code Timer", "Coding session paused (idle)")
            was_active = False
        
        if not connected_clients:
            continue
        
        message = json.dumps({
            "type": "status",
            "lastActivityAt": last_activity_at,
            "idleThresholdMs": IDLE_THRESHOLD_MS,
            "connectedClients": len(connected_clients),
            "connected": True
        })
        
        dead_clients = set()
        for ws in connected_clients:
            try:
                await ws.send_str(message)
            except Exception:
                dead_clients.add(ws)
        
        connected_clients.difference_update(dead_clients)


def create_app():
    app = web.Application()
    
    # CORS middleware for file:// origins
    @web.middleware
    async def cors_middleware(request, handler):
        response = await handler(request)
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        return response
    
    app.middlewares.append(cors_middleware)
    
    app.router.add_post('/heartbeat', heartbeat_handler)
    app.router.add_get('/heartbeat', heartbeat_handler)  # Allow GET for simple curl
    app.router.add_get('/status', status_handler)
    app.router.add_get('/ws', websocket_handler)
    
    return app


async def main():
    app = create_app()
    runner = web.AppRunner(app)
    await runner.setup()
    
    site = web.TCPSite(runner, '127.0.0.1', WS_PORT)
    await site.start()
    
    print(f"╔══════════════════════════════════════════╗")
    print(f"║  Code Activity Server                    ║")
    print(f"║  WebSocket: ws://127.0.0.1:{WS_PORT}/ws       ║")
    print(f"║  Heartbeat: http://127.0.0.1:{WS_PORT}/heartbeat ║")
    print(f"║  Status:    http://127.0.0.1:{WS_PORT}/status    ║")
    print(f"╚══════════════════════════════════════════╝")
    
    # Start periodic broadcast
    asyncio.create_task(periodic_status_broadcast())
    
    # Keep running
    await asyncio.Event().wait()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutting down...")
