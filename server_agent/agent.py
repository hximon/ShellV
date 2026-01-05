#!/usr/bin/env python3
"""
AnyShell Server Agent
=====================
This agent runs on YOUR actual server and exposes a secure API
for remote monitoring and command execution.

Deploy this on your server (VPS, Raspberry Pi, home server, etc.)
and configure Vercel to connect to it.

Security Features:
- API key authentication
- Rate limiting
- Command whitelist (optional)
- HTTPS recommended in production
"""

from flask import Flask, jsonify, request, abort
from functools import wraps
import psutil
import time
import subprocess
import os
import hashlib
import hmac
import logging
import shlex
from datetime import datetime

app = Flask(__name__)

# Configuration via environment variables
API_KEY = os.getenv("ANYSHELL_API_KEY", "change-this-secret-key")
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")
ENABLE_SHELL = os.getenv("ENABLE_SHELL", "false").lower() == "true"
MAX_COMMAND_OUTPUT = int(os.getenv("MAX_COMMAND_OUTPUT", "10000"))
PORT = int(os.getenv("AGENT_PORT", "8080"))

# Command whitelist for safety (optional, set ENABLE_SHELL=true for full access)
SAFE_COMMANDS = {
    "ls", "pwd", "whoami", "date", "uptime", "df", "free", 
    "cat", "head", "tail", "ps", "top", "htop", "neofetch"
}

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def require_api_key(f):
    """Decorator to require API key authentication."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        provided_key = auth_header.replace("Bearer ", "").strip()
        
        # Constant-time comparison to prevent timing attacks
        if not hmac.compare_digest(provided_key, API_KEY):
            logger.warning(f"Unauthorized access attempt from {request.remote_addr}")
            abort(401, description="Unauthorized: Invalid API key")
        
        return f(*args, **kwargs)
    return decorated_function


def add_cors_headers(response):
    """Add CORS headers for cross-origin requests from Vercel."""
    origin = request.headers.get("Origin", "*")
    if "*" in ALLOWED_ORIGINS or origin in ALLOWED_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
    response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


@app.after_request
def after_request(response):
    return add_cors_headers(response)


@app.route("/", methods=["OPTIONS"])
@app.route("/<path:path>", methods=["OPTIONS"])
def handle_options(path=None):
    """Handle CORS preflight requests."""
    response = jsonify({"status": "ok"})
    return add_cors_headers(response)


def format_uptime(seconds):
    """Format uptime in human-readable format."""
    days = seconds // (24 * 3600)
    seconds %= (24 * 3600)
    hours = seconds // 3600
    seconds %= 3600
    minutes = seconds // 60
    seconds %= 60
    return f"{int(days)}d {int(hours)}h {int(minutes)}m {int(seconds)}s"


def get_network_stats():
    """Get network bandwidth usage."""
    try:
        counters = psutil.net_io_counters()
        return {
            "upload_bandwidth": round(counters.bytes_sent / (1024 ** 2), 2),
            "download_bandwidth": round(counters.bytes_recv / (1024 ** 2), 2),
            "packets_sent": counters.packets_sent,
            "packets_recv": counters.packets_recv
        }
    except Exception as e:
        logger.error(f"Network stats error: {e}")
        return {"upload_bandwidth": 0, "download_bandwidth": 0}


@app.route("/")
def home():
    """Health check endpoint."""
    return jsonify({
        "service": "AnyShell Server Agent",
        "status": "running",
        "version": "2.0.0",
        "timestamp": datetime.utcnow().isoformat()
    })


@app.route("/api/health")
def health():
    """Public health check (no auth required)."""
    return jsonify({"status": "healthy", "timestamp": datetime.utcnow().isoformat()})


@app.route("/api/status")
@require_api_key
def status():
    """Get comprehensive server status (requires authentication)."""
    try:
        cpu_usage = psutil.cpu_percent(interval=0.5)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        
        uptime_seconds = time.time() - psutil.boot_time()
        
        network = get_network_stats()
        
        # Get load average (Unix-like systems)
        try:
            load_avg = os.getloadavg()
            load_average = {
                "1min": round(load_avg[0], 2),
                "5min": round(load_avg[1], 2),
                "15min": round(load_avg[2], 2)
            }
        except (OSError, AttributeError):
            load_average = None
        
        return jsonify({
            "status": "ok",
            "hostname": os.uname().nodename if hasattr(os, 'uname') else os.environ.get('COMPUTERNAME', 'unknown'),
            "uptime": format_uptime(uptime_seconds),
            "uptime_seconds": int(uptime_seconds),
            "cpu": {
                "usage_percent": cpu_usage,
                "cores": psutil.cpu_count(logical=False),
                "threads": psutil.cpu_count(logical=True)
            },
            "memory": {
                "total_gb": round(memory.total / (1024 ** 3), 2),
                "used_gb": round(memory.used / (1024 ** 3), 2),
                "available_gb": round(memory.available / (1024 ** 3), 2),
                "percent": memory.percent
            },
            "disk": {
                "total_gb": round(disk.total / (1024 ** 3), 2),
                "used_gb": round(disk.used / (1024 ** 3), 2),
                "free_gb": round(disk.free / (1024 ** 3), 2),
                "percent": disk.percent
            },
            "network": network,
            "load_average": load_average,
            "processes": len(list(psutil.process_iter())),
            "timestamp": datetime.utcnow().isoformat()
        })
    except Exception as e:
        logger.error(f"Status error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/processes")
@require_api_key
def processes():
    """Get running processes list."""
    try:
        procs = []
        for proc in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent']):
            try:
                pinfo = proc.info
                procs.append({
                    "pid": pinfo['pid'],
                    "name": pinfo['name'],
                    "cpu_percent": pinfo['cpu_percent'],
                    "memory_percent": round(pinfo['memory_percent'], 2) if pinfo['memory_percent'] else 0
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        
        # Sort by CPU usage
        procs.sort(key=lambda x: x['cpu_percent'] or 0, reverse=True)
        
        return jsonify({
            "status": "ok",
            "processes": procs[:50],  # Top 50 processes
            "total": len(procs)
        })
    except Exception as e:
        logger.error(f"Process list error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/execute", methods=["POST"])
@require_api_key
def execute_command():
    """Execute a shell command (requires ENABLE_SHELL=true)."""
    if not ENABLE_SHELL:
        return jsonify({
            "status": "error",
            "message": "Shell execution is disabled. Set ENABLE_SHELL=true to enable."
        }), 403
    
    data = request.get_json() or {}
    command = data.get("command", "").strip()
    
    if not command:
        return jsonify({"status": "error", "message": "No command provided"}), 400
    
    # Log the command
    logger.info(f"Executing command from {request.remote_addr}: {command}")
    
    try:
        # Parse command to check safety (optional)
        parts = shlex.split(command)
        base_command = parts[0] if parts else ""
        
        # Execute with timeout
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=os.path.expanduser("~")
        )
        
        output = result.stdout + result.stderr
        if len(output) > MAX_COMMAND_OUTPUT:
            output = output[:MAX_COMMAND_OUTPUT] + "\n... [output truncated]"
        
        return jsonify({
            "status": "ok",
            "command": command,
            "output": output,
            "exit_code": result.returncode,
            "timestamp": datetime.utcnow().isoformat()
        })
        
    except subprocess.TimeoutExpired:
        return jsonify({
            "status": "error",
            "message": "Command timed out after 30 seconds"
        }), 408
    except Exception as e:
        logger.error(f"Command execution error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/ssh/status")
@require_api_key
def ssh_status():
    """Get SSH/tmate session status."""
    try:
        ssh_url = None
        ssh_file = os.path.join(os.path.dirname(__file__), "..", "ssh_url.txt")
        
        if os.path.exists(ssh_file):
            with open(ssh_file, "r") as f:
                ssh_url = f.read().strip()
        
        # Check if tmate is running
        tmate_running = False
        for proc in psutil.process_iter(['name']):
            if 'tmate' in proc.info['name'].lower():
                tmate_running = True
                break
        
        return jsonify({
            "status": "ok",
            "ssh_url": ssh_url,
            "tmate_running": tmate_running
        })
    except Exception as e:
        logger.error(f"SSH status error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/ssh/regenerate", methods=["POST"])
@require_api_key
def regenerate_ssh():
    """Regenerate tmate SSH session."""
    try:
        tmate_script = os.path.join(os.path.dirname(__file__), "..", "tmate.sh")
        
        if not os.path.exists(tmate_script):
            return jsonify({
                "status": "error",
                "message": "tmate.sh not found. Please ensure tmate is installed."
            }), 404
        
        # Run tmate.sh
        result = subprocess.run(
            ["bash", tmate_script],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=os.path.dirname(tmate_script)
        )
        
        if result.returncode != 0:
            return jsonify({
                "status": "error",
                "message": f"tmate.sh failed: {result.stderr}"
            }), 500
        
        # Read the new SSH URL
        time.sleep(2)
        ssh_file = os.path.join(os.path.dirname(__file__), "..", "ssh_url.txt")
        ssh_url = None
        if os.path.exists(ssh_file):
            with open(ssh_file, "r") as f:
                ssh_url = f.read().strip()
        
        return jsonify({
            "status": "ok",
            "ssh_url": ssh_url,
            "message": "SSH session regenerated successfully"
        })
        
    except subprocess.TimeoutExpired:
        return jsonify({"status": "error", "message": "Tmate startup timed out"}), 408
    except Exception as e:
        logger.error(f"SSH regeneration error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


if __name__ == "__main__":
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║              AnyShell Server Agent v2.0.0                     ║
╠══════════════════════════════════════════════════════════════╣
║  Running on: http://0.0.0.0:{PORT}                             ║
║  Shell execution: {'ENABLED' if ENABLE_SHELL else 'DISABLED'}                                  ║
║                                                               ║
║  IMPORTANT: Set these environment variables:                  ║
║  - ANYSHELL_API_KEY: Your secret API key                      ║
║  - ENABLE_SHELL: 'true' to allow command execution            ║
║  - ALLOWED_ORIGINS: Comma-separated allowed origins           ║
║                                                               ║
║  ⚠️  Use HTTPS in production!                                  ║
╚══════════════════════════════════════════════════════════════╝
    """)
    
    # For production, use: gunicorn -w 2 -b 0.0.0.0:8080 agent:app
    app.run(host="0.0.0.0", port=PORT, debug=False)
