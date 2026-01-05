# AnyShell v2.0 - Deployment Guide

## 🏗️ New Architecture

AnyShell v2.0 uses a **hybrid architecture** that enables secure remote server access through Vercel:

```
┌─────────────────┐     HTTPS      ┌─────────────────┐     HTTPS      ┌──────────────────┐
│   User Browser  │───────────────▶│  Vercel         │───────────────▶│  Your Server     │
│                 │◀───────────────│  (Dashboard +   │◀───────────────│  (Agent)         │
│                 │                │   API Gateway)  │                │                  │
└─────────────────┘                └─────────────────┘                └──────────────────┘
```

### Components:

1. **Vercel Dashboard** (`api/index.py`): Hosts the web UI and proxies requests to your server
2. **Server Agent** (`server_agent/agent.py`): Runs on YOUR server, handles monitoring and commands
3. **Frontend** (`templates/index.html`): Beautiful dashboard with real-time stats and terminal

---

## 🚀 Quick Start

### Step 1: Deploy Server Agent on Your Machine

Your server can be a VPS, Raspberry Pi, home server, or any Linux machine with internet access.

```bash
# Clone the repository
git clone https://github.com/biswajr/AnyShell.git
cd AnyShell/server_agent

# Install dependencies
pip install -r requirements.txt

# Set environment variables
export ANYSHELL_API_KEY="your-secret-api-key-here"
export ENABLE_SHELL="true"  # Only if you want remote command execution
export AGENT_PORT="8080"

# Run the agent (development)
python agent.py

# Run the agent (production with gunicorn)
gunicorn -w 2 -b 0.0.0.0:8080 agent:app
```

### Step 2: Expose Your Server to the Internet

Your server agent needs to be accessible from the internet. Options:

1. **Port Forwarding**: Forward port 8080 on your router to your server
2. **Cloudflare Tunnel**: Free and secure way to expose local services
3. **ngrok**: Quick way to get a public URL for testing
4. **VPS**: If your server is a VPS, it's already accessible

**Example with Cloudflare Tunnel:**
```bash
cloudflared tunnel --url http://localhost:8080
```

### Step 3: Deploy Vercel Dashboard

1. Fork or push this repository to your GitHub account

2. Go to [Vercel](https://vercel.com) and import the repository

3. Add these **Environment Variables** in Vercel:

   | Variable | Description | Example |
   |----------|-------------|---------|
   | `SERVER_URL` | Your server's public URL | `https://your-server.example.com:8080` |
   | `API_KEY` | Secret key (must match server) | `your-secret-api-key-here` |
   | `DASHBOARD_PASSWORD` | Optional: Protect dashboard | `my-dashboard-password` |
   | `SESSION_SECRET` | Random string for sessions | `random-32-char-string` |

4. Deploy!

---

## 🔐 Security Considerations

### ⚠️ IMPORTANT SECURITY NOTES:

1. **Always use HTTPS** for your server agent in production
2. **Use strong API keys** - generate with: `python -c "import secrets; print(secrets.token_urlsafe(32))"`
3. **Set a dashboard password** to prevent unauthorized access
4. **Be careful with ENABLE_SHELL** - only enable if you trust all dashboard users
5. **Use firewall rules** to restrict agent access to Vercel's IPs if possible

### Recommended Setup:

```bash
# Generate secure keys
export ANYSHELL_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
export ENABLE_SHELL="false"  # Start with this disabled
export ALLOWED_ORIGINS="https://your-vercel-app.vercel.app"
```

---

## 📁 File Structure

```
AnyShell/
├── api/
│   └── index.py          # Vercel API Gateway (deploys to Vercel)
├── server_agent/
│   ├── agent.py          # Server Agent (runs on YOUR server)
│   └── requirements.txt  # Agent dependencies
├── templates/
│   ├── index.html        # Dashboard UI
│   └── login.html        # Login page
├── static/
│   └── style.css         # Styles
├── vercel.json           # Vercel configuration
├── Dockerfile            # Docker deployment (alternative)
└── requirements.txt      # Vercel dependencies
```

---

## 🔧 Environment Variables Reference

### Vercel Environment Variables:

| Variable | Required | Description |
|----------|----------|-------------|
| `SERVER_URL` | Yes | Full URL to your server agent |
| `API_KEY` | Yes | Secret key for authentication |
| `DASHBOARD_PASSWORD` | No | Password to protect the dashboard |
| `SESSION_SECRET` | No | Secret for session management |
| `REQUEST_TIMEOUT` | No | Timeout for server requests (default: 10s) |

### Server Agent Environment Variables:

| Variable | Required | Description |
|----------|----------|-------------|
| `ANYSHELL_API_KEY` | Yes | Secret key (must match Vercel's API_KEY) |
| `ENABLE_SHELL` | No | Set to "true" to enable command execution |
| `AGENT_PORT` | No | Port to run on (default: 8080) |
| `ALLOWED_ORIGINS` | No | Comma-separated allowed CORS origins |
| `MAX_COMMAND_OUTPUT` | No | Max output length (default: 10000) |

---

## 🐳 Docker Deployment (Full Stack)

For a simpler deployment with everything in one container:

```bash
# Build and run
docker build -t anyshell .
docker run -d -p 8080:8080 \
  -e ANYSHELL_API_KEY="your-secret-key" \
  -e ENABLE_SHELL="true" \
  anyshell
```

Or use docker-compose:

```bash
docker-compose up -d
```

---

## 🛠️ API Endpoints

### Server Agent Endpoints:

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/` | GET | No | Health check |
| `/api/health` | GET | No | Public health check |
| `/api/status` | GET | Yes | Full server status |
| `/api/processes` | GET | Yes | Running processes |
| `/api/execute` | POST | Yes | Execute command |
| `/api/ssh/status` | GET | Yes | SSH/tmate status |
| `/api/ssh/regenerate` | POST | Yes | Regenerate SSH |

### Vercel Endpoints:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Dashboard |
| `/login` | GET/POST | Login page |
| `/status` | GET | Server status (proxied) |
| `/ssh` | GET | SSH URL (proxied) |
| `/regenerate` | POST | Regenerate SSH (proxied) |
| `/execute` | POST | Execute command (proxied) |
| `/health` | GET | Health check |

---

## 🤔 Troubleshooting

### "Cannot connect to server"
- Check that your server agent is running
- Verify the SERVER_URL is correct and accessible
- Check firewall rules

### "Authentication failed"
- Ensure API_KEY matches on both Vercel and your server

### "Shell execution is disabled"
- Set `ENABLE_SHELL=true` on your server agent

### Dashboard shows "Demo Mode"
- Configure SERVER_URL and API_KEY in Vercel environment variables

---

## 📄 License

MIT License - See [LICENSE](LICENSE) for details.
