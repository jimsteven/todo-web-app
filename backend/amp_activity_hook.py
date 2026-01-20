#!/usr/bin/env python3
"""
Amp Activity Hook - Detects Amp user interaction and sends heartbeats.

Only sends heartbeats when:
- CPU spikes (indicating user sent a message and Amp is working)
- NOT during idle sustained low CPU

Usage:
    python amp_activity_hook.py &
"""

import subprocess
import time
import urllib.request
import signal
import sys

HEARTBEAT_URL = "http://127.0.0.1:8765/heartbeat"
CHECK_INTERVAL = 2  # seconds
SPIKE_THRESHOLD = 8.0  # CPU % spike to trigger heartbeat
IDLE_THRESHOLD = 2.0   # CPU % considered "idle"
AMP_PROCESS_NAMES = ["amp", "node"]

# State
last_cpu = 0.0
last_heartbeat_time = 0
heartbeat_cooldown = 5  # Don't send more than once per 5 seconds
active_session_timeout = 30  # Keep sending heartbeats for 30s after a spike


def get_amp_cpu_usage():
    """Get CPU usage of Amp-related processes."""
    try:
        result = subprocess.run(
            ["ps", "-eo", "pid,pcpu,comm"],
            capture_output=True,
            text=True,
            timeout=5
        )
        
        total_cpu = 0.0
        for line in result.stdout.strip().split('\n')[1:]:
            parts = line.split()
            if len(parts) >= 3:
                try:
                    cpu = float(parts[1])
                    comm = parts[2].lower()
                    if any(name in comm for name in AMP_PROCESS_NAMES):
                        total_cpu += cpu
                except (ValueError, IndexError):
                    continue
        
        return total_cpu
    except Exception:
        return 0.0


def send_heartbeat():
    """Send heartbeat to the activity server."""
    try:
        req = urllib.request.Request(
            HEARTBEAT_URL,
            method='POST',
            headers={'Content-Type': 'application/json'}
        )
        urllib.request.urlopen(req, timeout=2)
        return True
    except Exception:
        return False


def main():
    global last_cpu, last_heartbeat_time
    
    print("╔═══════════════════════════════════════════╗")
    print("║  Amp Activity Hook (Spike Detection)      ║")
    print("║  Only tracks user interaction spikes      ║")
    print("║  Press Ctrl+C to stop                     ║")
    print("╚═══════════════════════════════════════════╝")
    
    last_spike_time = 0
    
    def signal_handler(sig, frame):
        print("\n✓ Amp activity hook stopped")
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    while True:
        try:
            cpu = get_amp_cpu_usage()
            now = time.time()
            
            # Detect CPU spike (was low, now high)
            is_spike = last_cpu < IDLE_THRESHOLD and cpu >= SPIKE_THRESHOLD
            
            # Check if we're in an active session (recent spike)
            in_active_session = (now - last_spike_time) < active_session_timeout and cpu > IDLE_THRESHOLD
            
            if is_spike:
                last_spike_time = now
                print(f"[{time.strftime('%H:%M:%S')}] ⚡ Spike detected (CPU: {last_cpu:.1f}% → {cpu:.1f}%)")
            
            # Send heartbeat if spike detected or in active session
            should_send = is_spike or in_active_session
            can_send = (now - last_heartbeat_time) >= heartbeat_cooldown
            
            if should_send and can_send:
                if send_heartbeat():
                    print(f"[{time.strftime('%H:%M:%S')}] ♥ Heartbeat sent (CPU: {cpu:.1f}%)")
                    last_heartbeat_time = now
                else:
                    print(f"[{time.strftime('%H:%M:%S')}] ⚠ Server not reachable")
            
            last_cpu = cpu
            time.sleep(CHECK_INTERVAL)
            
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(CHECK_INTERVAL)


if __name__ == '__main__':
    main()
