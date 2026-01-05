"""
AnyShell - Vercel Serverless Dashboard
========================================
A serverless dashboard that shows:
1. Vercel container stats (the environment running your functions)
2. Telegram bot activity logs
3. System information

Note: Stats shown are from Vercel's ephemeral containers, not a persistent server.
"""

from flask import Flask, jsonify, render_template, request, session, redirect
import psutil
import time
import logging
import os
from datetime import datetime
import requests

app = Flask(__name__, 
            template_folder='../templates',
            static_folder='../static')

# Secret key for session management
app.secret_key = os.getenv("SESSION_SECRET", "default-secret-change-me")

# Logging setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configuration
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")

# In-memory activity log (shared with telegram_webhook via import)
activity_log = []


def format_uptime(seconds):
    """Format uptime in human-readable format."""
    days = seconds // (24 * 3600)
    seconds %= (24 * 3600)
    hours = seconds // 3600
    seconds %= 3600
    minutes = seconds // 60
    seconds %= 60
    return f"{int(days)}d {int(hours)}h {int(minutes)}m {int(seconds)}s"


def get_container_status():
    """Get Vercel container status (ephemeral - resets each invocation)."""
    try:
        cpu_usage = psutil.cpu_percent(interval=0.5)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage('/')

        # Container uptime (time since this function started)
        uptime_seconds = time.time() - psutil.boot_time()

        # Network stats
        try:
            net = psutil.net_io_counters()
            network = {
                "upload_mb": round(net.bytes_sent / (1024 ** 2), 2),
                "download_mb": round(net.bytes_recv / (1024 ** 2), 2)
            }
        except:
            network = {"upload_mb": 0, "download_mb": 0}

        return {
            "status": "ok",
            "environment": "Vercel Serverless",
            "note": "Stats are from Vercel's ephemeral container, not a persistent server",
            "uptime": format_uptime(uptime_seconds),
            "cpu_usage": cpu_usage,
            "memory": {
                "total_gb": round(memory.total / (1024 ** 3), 2),
                "used_gb": round(memory.used / (1024 ** 3), 2),
                "percent": memory.percent
            },
            "disk": {
                "total_gb": round(disk.total / (1024 ** 3), 2),
                "used_gb": round(disk.used / (1024 ** 3), 2),
                "percent": disk.percent
            },
            "network": network,
            "processes": len(list(psutil.process_iter())),
            "timestamp": datetime.utcnow().isoformat()
        }
    except Exception as e:
        logger.error(f"Error getting container status: {e}")
        return {"status": "error", "message": str(e)}


def get_bot_status():
    """Get Telegram bot status."""
    if not BOT_TOKEN:
        return {
            "configured": False,
            "message": "Bot token not set. Add TELEGRAM_BOT_TOKEN to environment."
        }
    
    try:
        response = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getMe",
            timeout=5
        )
        data = response.json()
        
        if data.get("ok"):
            bot_info = data.get("result", {})
            return {
                "configured": True,
                "username": bot_info.get("username"),
                "name": bot_info.get("first_name"),
                "can_read_messages": bot_info.get("can_read_all_group_messages", False)
            }
        else:
            return {
                "configured": False,
                "message": data.get("description", "Unknown error")
            }
    except Exception as e:
        return {
            "configured": False,
            "message": str(e)
        }


def get_webhook_status():
    """Get current webhook configuration."""
    if not BOT_TOKEN:
        return {"configured": False}
    
    try:
        response = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getWebhookInfo",
            timeout=5
        )
        data = response.json()
        
        if data.get("ok"):
            info = data.get("result", {})
            return {
                "configured": bool(info.get("url")),
                "url": info.get("url", ""),
                "pending_updates": info.get("pending_update_count", 0),
                "last_error": info.get("last_error_message"),
                "last_error_date": info.get("last_error_date")
            }
    except:
        pass
    
    return {"configured": False}


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login page."""
    if not DASHBOARD_PASSWORD:
        return redirect('/')
    
    if request.method == 'POST':
        if request.form.get('password') == DASHBOARD_PASSWORD:
            session['authenticated'] = True
            return redirect('/')
        return render_template('login.html', error="Invalid password")
    
    return render_template('login.html', error=None)


@app.route('/logout')
def logout():
    """Logout."""
    session.clear()
    return redirect('/login')


@app.route('/status')
def status():
    """Get system status for dashboard."""
    container = get_container_status()
    
    # Transform to match frontend expectations
    return jsonify({
        "status": container.get("status", "ok"),
        "environment": container.get("environment", "Vercel Serverless"),
        "note": container.get("note", ""),
        "uptime": container.get("uptime", "N/A"),
        "ping_status": "N/A (serverless)",
        "current_tasks": container.get("processes", 0),
        "cpu_usage": container.get("cpu_usage", 0),
        "memory_total": container.get("memory", {}).get("total_gb", 0),
        "memory_used": container.get("memory", {}).get("used_gb", 0),
        "memory_percent": container.get("memory", {}).get("percent", 0),
        "disk_total": container.get("disk", {}).get("total_gb", 0),
        "disk_used": container.get("disk", {}).get("used_gb", 0),
        "disk_percent": container.get("disk", {}).get("percent", 0),
        "upload_bandwidth": container.get("network", {}).get("upload_mb", 0),
        "download_bandwidth": container.get("network", {}).get("download_mb", 0),
        "ssh_url": "SSH not available on Vercel (serverless)",
        "timestamp": container.get("timestamp")
    })


@app.route('/bot_status')
def bot_status():
    """Get Telegram bot status."""
    return jsonify({
        "bot": get_bot_status(),
        "webhook": get_webhook_status()
    })


@app.route('/activity_log')
def get_activity_log():
    """Get activity log (forwarded messages, etc.)."""
    # Try to import from telegram_webhook module
    try:
        from api.telegram_webhook import activity_log as telegram_log
        return jsonify({
            "status": "ok",
            "log": telegram_log,
            "count": len(telegram_log)
        })
    except:
        return jsonify({
            "status": "ok",
            "log": activity_log,
            "count": len(activity_log),
            "note": "Using local log (may be empty on cold start)"
        })


@app.route('/setup_webhook', methods=['POST'])
def setup_webhook():
    """Set up the Telegram webhook."""
    if not BOT_TOKEN:
        return jsonify({"error": "Bot token not configured"}), 400
    
    # Get the base URL
    host = request.headers.get('X-Forwarded-Host', request.host)
    protocol = request.headers.get('X-Forwarded-Proto', 'https')
    webhook_url = f"{protocol}://{host}/api/telegram_webhook"
    
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook",
            json={"url": webhook_url},
            timeout=10
        )
        result = response.json()
        result["webhook_url"] = webhook_url
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/health')
def health():
    """Health check endpoint."""
    return jsonify({
        "status": "ok",
        "platform": "Vercel Serverless",
        "timestamp": datetime.utcnow().isoformat()
    })


@app.route('/')
def home():
    """Home page - dashboard."""
    if DASHBOARD_PASSWORD and not session.get('authenticated'):
        return redirect('/login')
    
    return render_template("index.html")


# For local development
if __name__ == "__main__":
    app.run(debug=True, port=5000)
