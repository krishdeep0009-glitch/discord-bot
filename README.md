<div align="center">

# 🌩️ Blined Cloud VPS Manager

**Professional Discord Bot for Docker-based VPS Management**
**with Pterodactyl Panel + Wings support, systemd containers, and tmate SSH access.**

[![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)](https://python.org)
[![discord.py](https://img.shields.io/badge/discord.py-2.3+-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io)
[![Docker](https://img.shields.io/badge/Docker-SDK-2496ED?logo=docker&logoColor=white)](https://docker.com)
[![Pterodactyl](https://img.shields.io/badge/Pterodactyl-Panel%20%2B%20Wings-blue)](https://pterodactyl.io)
[![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)](https://sqlite.org)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

**Repository:** [github.com/krishdeep0009-glitch/discord-bot](https://github.com/krishdeep0009-glitch/discord-bot)

</div>

---

## 🗂️ Project Structure Tree

```
discord-bot/
│
├── blinedcloud_bot.py          # Main bot file (all commands + logic)
│   │
│   ├── CONFIG                  # Token, role IDs, Pterodactyl settings
│   ├── DATABASE (SQLite)
│   │   ├── users table         # Allowed hosting users
│   │   └── vps table           # All VPS instances + specs
│   │
│   ├── PTERODACTYL API
│   │   ├── ptero_get()         # GET requests to panel
│   │   ├── ptero_post()        # POST (suspend/unsuspend)
│   │   ├── ptero_delete()      # DELETE (force remove server)
│   │   ├── ptero_suspend()     # Suspend server on panel
│   │   ├── ptero_unsuspend()   # Unsuspend server on panel
│   │   └── ptero_remove()      # Force delete from panel
│   │
│   ├── DOCKER ENGINE
│   │   ├── provision()         # Create + configure VPS container
│   │   ├── regen()             # Regenerate tmate SSH session
│   │   └── stats()             # Live container resource stats
│   │
│   ├── FAKE /proc SYSTEM
│   │   ├── fake_mem()          # Generate /proc/meminfo content
│   │   ├── fake_cpu()          # Generate /proc/cpuinfo content
│   │   └── put()               # Write file into container via tar
│   │
│   ├── USER COMMANDS (8)
│   │   ├── /start              # Start VPS container
│   │   ├── /stop               # Stop VPS container
│   │   ├── /restart            # Restart VPS container
│   │   ├── /reinstall          # Wipe & rebuild VPS same specs
│   │   ├── /regen-ssh          # Fresh tmate SSH session
│   │   ├── /vps-performance    # Live stats (CPU/RAM/Disk/Net)
│   │   ├── /my-vps             # List owned VPS instances
│   │   └── /commands           # Show full help
│   │
│   ├── ADMIN COMMANDS (13)
│   │   ├── /deploy             # 1-click deploy (buttons + modal)
│   │   ├── /create             # Full param VPS creation
│   │   ├── /admin-add-user     # Grant hosting access
│   │   ├── /admin-remove-user  # Revoke hosting access
│   │   ├── /extend-vps         # Extend/remove auto-suspend
│   │   ├── /suspend-vps        # Suspend VPS + Pterodactyl sync
│   │   ├── /unsuspend-vps      # Unsuspend + Pterodactyl sync
│   │   ├── /remove-vps         # Delete VPS + Pterodactyl sync
│   │   ├── /fix-vps            # Force-remove stuck container
│   │   ├── /list-vps           # List all VPS on node
│   │   ├── /node-stats         # Host CPU/RAM/Disk/Docker stats
│   │   └── /ptero-status       # Pterodactyl panel connection info
│   │
│   ├── 1-CLICK DEPLOY FLOW
│   │   ├── OSView              # Button panel — choose OS
│   │   ├── CPUView             # Button panel — choose CPU
│   │   └── DeployModal         # Modal form — RAM/CPU/Disk/Days
│   │
│   └── AUTO-SUSPEND TASK
│       └── auto_suspend()      # Runs every 15 min, checks expiry
│
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variable template
├── .env                        # Your secrets (git-ignored)
├── .gitignore                  # Keeps secrets & venv out of git
├── blinedcloud.db              # SQLite DB (auto-created, git-ignored)
├── blinedcloud.log             # Log file (auto-created, git-ignored)
└── README.md                   # This file
```

---

## ✨ Complete Feature List

### 🐳 Docker Container VPS
| Feature | Detail |
|---|---|
| **Image** | `jrei/systemd-ubuntu` / `jrei/systemd-debian` — systemd pre-configured |
| **PID 1** | `/sbin/init` — real systemd, not `tail -f /dev/null` |
| **systemctl** | Fully works — start/stop/enable services, cron, nginx, apache etc. |
| **RAM limit** | Hard cap via `mem_limit` + `memswap_limit` = 0 swap |
| **CPU limit** | Exact cores via `cpu_quota` / `cpu_period` cgroup control |
| **Disk limit** | Exact GB via Docker `storage_opt size=XG` (overlay2 quota) |
| **Privileged** | `--privileged` for cgroup mgmt + /proc bind mounts |
| **tmpfs** | `/run`, `/run/lock`, `/tmp` as tmpfs (systemd requirement) |
| **cgroup** | `/sys/fs/cgroup` bind-mounted from host |

### 🖥️ Fake Specs (neofetch shows correct values)
| Feature | Detail |
|---|---|
| **Method** | `mount --bind` over `/proc/meminfo` and `/proc/cpuinfo` |
| **Tools fooled** | `neofetch`, `free -h`, `htop`, `cat /proc/meminfo`, `nproc` |
| **Persistence** | `/etc/rc.local` re-applies bind mounts on every restart |
| **RAM display** | Exactly matches what admin set in `/create` or `/deploy` |
| **CPU display** | Shows exact vCore count + chosen CPU name |
| **CPU vendor** | AMD Ryzen → `AuthenticAMD`, Intel Xeon → `GenuineIntel` |

### 🔑 Terminal Access
| Feature | Detail |
|---|---|
| **Method** | tmate SSH session only |
| **Web terminal** | ❌ Removed — was not working |
| **SSH command** | Sent privately via Discord DM only — never public |
| **Regenerate** | `/regen-ssh` kills old session, starts fresh |
| **Private** | Warning shown in every SSH response |

### 🦅 Pterodactyl Panel + Wings
| Feature | Detail |
|---|---|
| **Integration** | Optional — enable by setting `PTERO_URL` + `PTERO_API_KEY` in `.env` |
| **Suspend sync** | `/suspend-vps` and auto-expiry also suspend on Pterodactyl |
| **Unsuspend sync** | `/unsuspend-vps` also unsuspends on Pterodactyl |
| **Delete sync** | `/remove-vps` also force-deletes from Pterodactyl |
| **Node info** | `/ptero-status` shows all connected Wings nodes |
| **Connection check** | `/node-stats` shows Pterodactyl status inline |

### 🎛️ 1-Click Deploy (`/deploy`)
| Step | What happens |
|---|---|
| **Step 1** | Admin runs `/deploy @user` → OS button panel appears |
| **Step 2** | Admin clicks OS (Ubuntu 20/22/24, Debian 11/12) → CPU panel appears |
| **Step 3** | Admin clicks CPU (Ryzen 9 / Xeon Platinum) → Modal popup appears |
| **Modal** | Admin fills RAM, CPU cores, Disk GB, Auto-suspend days → Submit |
| **Result** | VPS provisioned, credentials sent to user DM, public ping in channel |

### ⏰ Auto-Expiry System
| Feature | Detail |
|---|---|
| **Set at creation** | `suspend_in_days` param in `/create` or `/deploy` modal |
| **Check interval** | Background task runs every 15 minutes |
| **On expiry** | Container stopped, status set to `suspended`, user DM'd |
| **Pterodactyl** | Also suspends on panel if configured |
| **Extend** | Admin can push back or remove expiry with `/extend-vps` |
| **Display** | Discord live timestamp shown in `/my-vps` and `/list-vps` |

### 🛡️ Security
| Feature | Detail |
|---|---|
| **Ownership** | Users can only manage their own VPS (checked on every command) |
| **Admin access** | Via Admin Role ID **or** Admin User IDs (set in `.env`) |
| **Suspended block** | Suspended VPS blocks owner start/restart commands |
| **Credentials** | SSH links sent DM-only, never in public channels |
| **Cleanup** | Failed provision auto-removes partial containers |
| **Conflict prevention** | `next_vps_id()` checks both DB and Docker to avoid 409 errors |

### 📊 Monitoring
| Feature | Detail |
|---|---|
| **CPU %** | Live, relative to assigned cores |
| **RAM** | Live usage vs assigned limit |
| **Disk** | Actual usage from `df` inside container |
| **Uptime** | Calculated from container start time |
| **Network** | RX and TX in MB |
| **Host stats** | `/node-stats` shows host CPU, RAM, Disk, Docker container counts |

---

## 🚀 Quick Start

### 1 — Clone
```bash
git clone https://github.com/krishdeep0009-glitch/discord-bot.git
cd discord-bot
```

### 2 — Install
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3 — Configure
```bash
cp .env.example .env
nano .env
```

```env
# Required
DISCORD_TOKEN=your_bot_token_here
ADMIN_ROLE_ID=123456789012345678
ADMIN_USER_IDS=your_discord_user_id_here

# Optional — Pterodactyl integration
PTERO_URL=https://panel.yourdomain.com
PTERO_API_KEY=ptla_xxxxxxxxxxxxxxxxxxxx
```

### 4 — Run
```bash
python blinedcloud_bot.py
```

### 5 — Keep alive (systemd service)
```bash
sudo nano /etc/systemd/system/blinedcloud.service
```
```ini
[Unit]
Description=Blined Cloud VPS Manager
After=network.target docker.service
Requires=docker.service

[Service]
Type=simple
User=YOUR_LINUX_USER
WorkingDirectory=/home/YOUR_LINUX_USER/discord-bot
ExecStart=/home/YOUR_LINUX_USER/discord-bot/venv/bin/python blinedcloud_bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl daemon-reload
sudo systemctl enable blinedcloud
sudo systemctl start blinedcloud
sudo journalctl -u blinedcloud -f   # live logs
```

---

## 🤖 Discord Bot Setup

1. [discord.com/developers/applications](https://discord.com/developers/applications) → **New Application**
2. **Bot** tab → **Add Bot** → copy **Token** → paste as `DISCORD_TOKEN`
3. **Privileged Gateway Intents** → ✅ Server Members Intent
4. **OAuth2 → URL Generator**
   - Scopes: `bot`, `applications.commands`
   - Permissions: `Send Messages`, `Embed Links`, `Read Message History`
5. Open generated URL → invite bot to your server
6. Right-click **Admin role** → **Copy ID** → paste as `ADMIN_ROLE_ID`
7. Right-click **your username** → **Copy ID** → paste as `ADMIN_USER_IDS`

> Enable Developer Mode: Discord → Settings → Advanced → Developer Mode ✅

---

## 📖 Command Reference

### 👤 User Commands

| Command | Description |
|---|---|
| `/start <vps_id>` | Start your VPS |
| `/stop <vps_id>` | Stop your VPS |
| `/restart <vps_id>` | Restart your VPS |
| `/reinstall <vps_id>` | Wipe & reinstall with same specs |
| `/regen-ssh <vps_id>` | Get fresh tmate SSH session (sent to DM) |
| `/vps-performance <vps_id>` | Live CPU, RAM, Disk, Uptime, Network stats |
| `/my-vps` | List all your VPS instances |
| `/commands` | Full command reference |

### 🛡️ Admin Commands

| Command | Description |
|---|---|
| `/deploy <user>` | 1-click deploy — buttons + modal form |
| `/create <user> <memory> <cpu> <disk> <os> <cpu_name> <suspend_in_days>` | Full parameter VPS creation |
| `/admin-add-user <user>` | Grant hosting access |
| `/admin-remove-user <user>` | Revoke hosting access |
| `/extend-vps <vps_id> <days>` | Extend or remove auto-suspend expiry |
| `/suspend-vps <vps_id>` | Stop & lock VPS (syncs to Pterodactyl) |
| `/unsuspend-vps <vps_id>` | Reactivate suspended VPS (syncs to Pterodactyl) |
| `/remove-vps <vps_id>` | Permanently delete VPS (syncs to Pterodactyl) |
| `/fix-vps <vps_id>` | Force-remove a stuck/orphaned container |
| `/list-vps` | List all VPS on the node |
| `/node-stats` | Host CPU, RAM, Disk, container counts + Pterodactyl status |
| `/ptero-status` | Pterodactyl panel connection + node list |

---

## 🖥️ OS Templates

| Choice | Docker Image | systemctl |
|---|---|---|
| Ubuntu 20.04 | `jrei/systemd-ubuntu:20.04` | ✅ |
| Ubuntu 22.04 | `jrei/systemd-ubuntu:22.04` | ✅ |
| Ubuntu 24.04 | `jrei/systemd-ubuntu:24.04` | ✅ |
| Debian 11 | `jrei/systemd-debian:11` | ✅ |
| Debian 12 | `jrei/systemd-debian:12` | ✅ |

## 🏷️ CPU Models

| Choice | Displayed in neofetch |
|---|---|
| AMD Ryzen 9 9950X | `AMD Ryzen 9 9950X 16-Core Processor` |
| Intel Xeon Platinum 8480+ | `Intel(R) Xeon(R) Platinum 8480+ @ 3.80GHz` |

---

## ⚠️ Host Requirements

```bash
# Docker running
sudo systemctl start docker

# Your user in docker group
sudo usermod -aG docker $USER && newgrp docker

# Check cgroup v2 (recommended for systemd containers)
ls /sys/fs/cgroup/cgroup.controllers && echo "cgroup v2 OK" || echo "Need cgroup v2"
```

**Enable cgroup v2** (if not already):
```bash
# Add to /etc/default/grub:
GRUB_CMDLINE_LINUX="systemd.unified_cgroup_hierarchy=1"

sudo update-grub && sudo reboot
```

---

## 🔄 Update

```bash
cd discord-bot
git pull
source venv/bin/activate
pip install -r requirements.txt
sudo systemctl restart blinedcloud
```

---

## 📋 Requirements

| Package | Version | Purpose |
|---|---|---|
| `discord.py` | ≥ 2.3.0 | Discord bot framework (slash commands, modals, buttons) |
| `docker` | ≥ 7.0.0 | Docker SDK — create/manage VPS containers |
| `psutil` | ≥ 5.9.0 | Host CPU/RAM/Disk monitoring |
| `requests` | ≥ 2.31.0 | Pterodactyl panel API calls |
| `python-dotenv` | ≥ 1.0.0 | Load `.env` config file |

---

## 📄 License

MIT — free to use, modify, and distribute.

---

<div align="center">

Made with ❤️ by [krishdeep0009-glitch](https://github.com/krishdeep0009-glitch)

**Powered by Blined Cloud**

</div>
