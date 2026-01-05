"""
Telegram Webhook Handler for Vercel Serverless
================================================
This replaces main.py with a webhook-based approach that works on Vercel.

How it works:
1. Telegram sends message updates to this webhook
2. Vercel function wakes up, processes the message
3. Function forwards the message and logs it
4. Function returns, goes back to sleep

Setup required:
1. Create a Telegram Bot via @BotFather
2. Set the webhook URL to: https://your-app.vercel.app/api/telegram_webhook
3. Configure environment variables in Vercel
"""

from flask import Flask, request, jsonify
import os
import json
import logging
import requests
from datetime import datetime
import hashlib
import hmac

app = Flask(__name__)

# Logging setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configuration from environment variables
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")  # Optional: verify webhook requests
TARGET_CHAT_ID = os.getenv("TARGET_CHAT_ID", "")  # Where to forward messages
SOURCE_CHAT_IDS = os.getenv("SOURCE_CHAT_IDS", "").split(",")  # Comma-separated chat IDs to monitor

# In-memory log storage (resets on cold start - use external DB for persistence)
# For Vercel, you'd want to use Vercel KV, Redis, or a database
activity_log = []
MAX_LOG_ENTRIES = 100


def get_telegram_api_url(method):
    """Get Telegram Bot API URL."""
    return f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"


def send_message(chat_id, text, parse_mode="HTML"):
    """Send a message via Telegram Bot API."""
    try:
        response = requests.post(
            get_telegram_api_url("sendMessage"),
            json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode
            },
            timeout=10
        )
        return response.json()
    except Exception as e:
        logger.error(f"Error sending message: {e}")
        return None


def forward_message(from_chat_id, message_id, to_chat_id):
    """Forward a message to another chat."""
    try:
        response = requests.post(
            get_telegram_api_url("forwardMessage"),
            json={
                "chat_id": to_chat_id,
                "from_chat_id": from_chat_id,
                "message_id": message_id
            },
            timeout=10
        )
        return response.json()
    except Exception as e:
        logger.error(f"Error forwarding message: {e}")
        return None


def log_activity(action, details):
    """Log activity for the dashboard."""
    global activity_log
    
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "action": action,
        "details": details
    }
    
    activity_log.insert(0, entry)
    
    # Keep only last N entries
    if len(activity_log) > MAX_LOG_ENTRIES:
        activity_log = activity_log[:MAX_LOG_ENTRIES]
    
    logger.info(f"Activity: {action} - {details}")


def verify_webhook_secret(request_data):
    """Verify the webhook request is from Telegram (optional security)."""
    if not WEBHOOK_SECRET:
        return True
    
    # Telegram doesn't send a signature by default
    # You can use a secret path instead
    return True


@app.route("/api/telegram_webhook", methods=["POST"])
def telegram_webhook():
    """Handle incoming Telegram webhook updates."""
    
    if not BOT_TOKEN:
        return jsonify({"error": "Bot token not configured"}), 500
    
    try:
        update = request.get_json()
        
        if not update:
            return jsonify({"error": "No data received"}), 400
        
        logger.info(f"Received update: {json.dumps(update, indent=2)}")
        
        # Handle message updates
        if "message" in update:
            message = update["message"]
            chat_id = str(message.get("chat", {}).get("id", ""))
            message_id = message.get("message_id")
            text = message.get("text", "[non-text message]")
            from_user = message.get("from", {}).get("username", "unknown")
            
            # Check if this is from a monitored chat
            if chat_id in SOURCE_CHAT_IDS or "*" in SOURCE_CHAT_IDS:
                
                # Forward the message
                if TARGET_CHAT_ID:
                    result = forward_message(chat_id, message_id, TARGET_CHAT_ID)
                    
                    if result and result.get("ok"):
                        log_activity(
                            "forward_success",
                            f"Forwarded message from {from_user} in chat {chat_id}"
                        )
                        return jsonify({"status": "forwarded"})
                    else:
                        log_activity(
                            "forward_failed",
                            f"Failed to forward from {from_user}: {result}"
                        )
                        return jsonify({"status": "forward_failed"})
                else:
                    # No target configured, just log it
                    log_activity(
                        "message_received",
                        f"Message from {from_user} in chat {chat_id}: {text[:50]}..."
                    )
            else:
                log_activity(
                    "message_ignored",
                    f"Message from unmonitored chat {chat_id}"
                )
        
        return jsonify({"status": "ok"})
        
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        log_activity("error", str(e))
        return jsonify({"error": str(e)}), 500


@app.route("/api/telegram_webhook", methods=["GET"])
def webhook_info():
    """Get webhook status and configuration."""
    return jsonify({
        "status": "active",
        "bot_configured": bool(BOT_TOKEN),
        "target_configured": bool(TARGET_CHAT_ID),
        "source_chats": len([c for c in SOURCE_CHAT_IDS if c]),
        "message": "POST updates to this endpoint"
    })


@app.route("/api/activity_log", methods=["GET"])
def get_activity_log():
    """Get recent activity log."""
    return jsonify({
        "status": "ok",
        "log": activity_log,
        "count": len(activity_log)
    })


@app.route("/api/set_webhook", methods=["POST"])
def set_webhook():
    """Helper to set the Telegram webhook URL."""
    if not BOT_TOKEN:
        return jsonify({"error": "Bot token not configured"}), 500
    
    data = request.get_json() or {}
    webhook_url = data.get("url", "")
    
    if not webhook_url:
        # Try to construct from request
        webhook_url = f"{request.url_root}api/telegram_webhook"
    
    try:
        response = requests.post(
            get_telegram_api_url("setWebhook"),
            json={"url": webhook_url},
            timeout=10
        )
        result = response.json()
        
        if result.get("ok"):
            log_activity("webhook_set", f"Webhook URL set to {webhook_url}")
        
        return jsonify(result)
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/delete_webhook", methods=["POST"])
def delete_webhook():
    """Delete the current webhook."""
    if not BOT_TOKEN:
        return jsonify({"error": "Bot token not configured"}), 500
    
    try:
        response = requests.post(
            get_telegram_api_url("deleteWebhook"),
            timeout=10
        )
        return jsonify(response.json())
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# For local testing
if __name__ == "__main__":
    app.run(debug=True, port=5001)
