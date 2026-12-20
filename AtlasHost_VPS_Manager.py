"""
╔═══════════════════════════════════════════════════════╗
║           AtlasHost VPS Manager Bot                  ║
║  Server: 180GB RAM | 94 Core CPU | Docker + systemd  ║
║  • Docker-in-Docker VPS containers                   ║
║  • Full systemctl support                            ║
║  • sshx browser SSH access (sent via private DM)     ║
║  • Interactive !manage panel (Start/Stop/Reinstall)  ║
║  • Admin /list command with live node usage          ║
║  • Fake neofetch specs                               ║
║  • Pterodactyl Panel + Wings                         ║
║  • 1-click deploy                                    ║
╚═══════════════════════════════════════════════════════╝
"""

import os, io, re, time, random, tarfile, asyncio, logging, sqlite3, datetime
import discord, docker, psutil, requests
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────
DISCORD_TOKEN  = os.getenv("DISCORD_TOKEN", "")
ADMIN_ROLE_ID  = int(os.getenv("ADMIN_ROLE_ID", "0"))
ADMIN_USER_IDS = {
    int(x) for x in os.getenv("ADMIN_USER_IDS", "").split(",")
    if x.strip().isdigit()
}
PTERO_URL  = os.getenv("PTERO_URL", "").rstrip("/")
PTERO_KEY  = os.getenv("PTERO_API_KEY", "")
PTERO_ON   = bool(PTERO_URL and PTERO_KEY)

# ─────────────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("dracohost.log"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("AtlasHost")

# ─────────────────────────────────────────────────────
# COLORS
# ─────────────────────────────────────────────────────
BLUE   = 0x5865F2
GREEN  = 0x57F287
RED    = 0xED4245
YELLOW = 0xFEE75C
DARK   = 0x2F3136
FOOTER = "Powered by AtlasHost"
LOGO_URL = os.getenv("LOGO_URL", "")  # optional — set in .env for embed thumbnail

# ─────────────────────────────────────────────────────
# OS + CPU
# ─────────────────────────────────────────────────────
OS_MAP = {
    "ubuntu20": ("jrei/systemd-ubuntu:20.04", "Ubuntu 20.04"),
    "ubuntu22": ("jrei/systemd-ubuntu:22.04", "Ubuntu 22.04"),
    "ubuntu24": ("jrei/systemd-ubuntu:24.04", "Ubuntu 24.04"),
    "debian11": ("jrei/systemd-debian:11",    "Debian 11"),
    "debian12": ("jrei/systemd-debian:12",    "Debian 12"),
}
CPU_MAP = {
    "ryzen9": "AMD Ryzen 9 9950X 16-Core Processor",
    "xeon":   "Intel(R) Xeon(R) Platinum 8480+ @ 3.80GHz",
}
GPU_MAP = {
    "rtx5070": "NVIDIA RTX 5070",
}
GPU_VRAM_MB = {
    "rtx5070": 12288,
}

DB_FILE = "dracohost.db"
SSHX_URL_RE = re.compile(r"https://sshx\.io/s/[A-Za-z0-9_#-]+")

# ─────────────────────────────────────────────────────
# DATABASE
# ─────────────────────────────────────────────────────
def get_db():
    c = sqlite3.connect(DB_FILE)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    c = get_db()
    try:
        with c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS allowed_users (
                    user_id  INTEGER PRIMARY KEY,
                    added_by INTEGER,
                    added_at TEXT DEFAULT (datetime('now'))
                );
                CREATE TABLE IF NOT EXISTS vps (
                    vps_id       TEXT    PRIMARY KEY,
                    owner_id     INTEGER NOT NULL,
                    container_id TEXT,
                    os_image     TEXT,
                    os_label     TEXT,
                    ram_mb       INTEGER,
                    cpu_cores    REAL,
                    disk_gb      INTEGER,
                    cpu_name     TEXT,
                    gpu_name     TEXT    DEFAULT NULL,
                    ssh_cmd      TEXT    DEFAULT '',
                    ptero_id     INTEGER DEFAULT NULL,
                    status       TEXT    DEFAULT 'running',
                    expires_at   TEXT    DEFAULT NULL,
                    created_at   TEXT    DEFAULT (datetime('now'))
                );
            """)
            try:
                c.execute("ALTER TABLE vps ADD COLUMN gpu_name TEXT DEFAULT NULL")
            except sqlite3.OperationalError:
                pass
    finally:
        c.close()
    log.info("Database ready.")

def fetch_vps(vps_id: str):
    c = get_db()
    try:
        return c.execute("SELECT * FROM vps WHERE vps_id=?", (vps_id,)).fetchone()
    finally:
        c.close()

def fetch_user_vps(uid: int, admin: bool = False):
    c = get_db()
    try:
        if admin:
            return c.execute("SELECT * FROM vps ORDER BY created_at DESC").fetchall()
        return c.execute(
            "SELECT * FROM vps WHERE owner_id=? ORDER BY created_at DESC", (uid,)
        ).fetchall()
    finally:
        c.close()

def set_vps_status(vps_id: str, status: str):
    c = get_db()
    try:
        with c:
            c.execute("UPDATE vps SET status=? WHERE vps_id=?", (status, vps_id))
    finally:
        c.close()

# ─────────────────────────────────────────────────────
# EMBED & DM HELPERS
# ─────────────────────────────────────────────────────
def em(title, desc="", color=BLUE, fields=None):
    e = discord.Embed(
        title=title,
        description=desc,
        color=color,
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    e.set_footer(text=FOOTER)
    if LOGO_URL:
        e.set_thumbnail(url=LOGO_URL)
    for n, v, i in (fields or []):
        e.add_field(name=n, value=v, inline=i)
    return e

async def send_sshx_dm(user: discord.abc.User, vps_id: str, url: str, note: str = "") -> bool:
    """Send sshx credentials strictly via private DM. Returns True if delivered."""
    desc = f"Keep this link private — anyone with it can access `{vps_id}`.\n\n**sshx Session:**\n{url}"
    if note:
        desc = f"{note}\n\n{desc}"
    try:
        await user.send(embed=em(f"Private sshx Access — {vps_id}", desc, GREEN))
        return True
    except (discord.Forbidden, discord.HTTPException):
        return False

# ─────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────
def get_docker():
    try:
        client = docker.from_env()
        client.ping()
        return client
    except FileNotFoundError:
        raise RuntimeError(
            "Docker socket not found!\n"
            "Run: `sudo systemctl start docker`"
        )
    except docker.errors.DockerException as e:
        raise RuntimeError(f"Docker error: {e}\nRun: `sudo systemctl start docker`")

def is_admin_member(user: discord.abc.User, guild: discord.Guild | None = None) -> bool:
    if user.id in ADMIN_USER_IDS:
        return True
    if guild and hasattr(user, "roles"):
        return any(r.id == ADMIN_ROLE_ID for r in user.roles)
    return False

def is_admin(ix: discord.Interaction) -> bool:
    return is_admin_member(ix.user, ix.guild)

def is_allowed(uid: int) -> bool:
    if uid in ADMIN_USER_IDS:
        return True
    c = get_db()
    try:
        return bool(c.execute(
            "SELECT 1 FROM allowed_users WHERE user_id=?", (uid,)
        ).fetchone())
    finally:
        c.close()

def owns(uid: int, vid: str) -> bool:
    c = get_db()
    try:
        return bool(c.execute(
            "SELECT 1 FROM vps WHERE vps_id=? AND owner_id=?", (vid, uid)
        ).fetchone())
    finally:
        c.close()

def next_id() -> str:
    c = get_db()
    try:
        row = c.execute("SELECT vps_id FROM vps ORDER BY vps_id DESC LIMIT 1").fetchone()
    finally:
        c.close()
    db_num = 1 if not row else int(row["vps_id"].split("-")[-1]) + 1
    dk_max = 0
    try:
        for ct in get_docker().containers.list(
            all=True, filters={"label": "managed-by=dracohost"}
        ):
            if ct.name.startswith("dracohost-vps-"):
                try:
                    dk_max = max(dk_max, int(ct.name.split("-")[-1]))
                except ValueError:
                    pass
    except Exception:
        pass
    return f"dracohost-vps-{max(db_num, dk_max + 1):04d}"

def gb(b):
    return round(b / 1024**3, 2)

def collect_temperature_report() -> list[str]:
    """Return host sensor readings. Linux exposes host sensors, not per-container temperatures."""
    try:
        sensors = psutil.sensors_temperatures(fahrenheit=False) or {}
    except (AttributeError, OSError):
        return ["Temperature sensors: unavailable on this host/OS"]
    readings = []
    for chip, entries in sensors.items():
        for entry in entries:
            if entry.current is None:
                continue
            label = entry.label.strip() if entry.label else chip
            readings.append(f"{label}: **{entry.current:.1f}°C**")
    return readings[:12] or ["Temperature sensors: not exposed by the host"]

def collect_node_and_vps_report() -> dict:
    """Gather live host node resource usage and all VPS rows with container states."""
    cpu_pct = psutil.cpu_percent(interval=0.4)
    cpu_logical = psutil.cpu_count(logical=True) or 0
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    load_str = "N/A"
    if hasattr(os, "getloadavg"):
        l1, l5, l15 = os.getloadavg()
        load_str = f"{l1:.2f}, {l5:.2f}, {l15:.2f}"

    rows = fetch_user_vps(0, admin=True)
    docker_states: dict[str, str] = {}
    try:
        for ct in get_docker().containers.list(all=True, filters={"label": "managed-by=dracohost"}):
            docker_states[ct.name] = ct.status
    except Exception:
        pass

    vps_items = []
    alloc_ram_mb = 0
    alloc_cpu = 0.0
    alloc_disk_gb = 0
    running_count = 0

    for r in rows:
        st = docker_states.get(r["vps_id"], r["status"] or "unknown")
        if st == "running":
            running_count += 1
        alloc_ram_mb += int(r["ram_mb"] or 0)
        alloc_cpu += float(r["cpu_cores"] or 0)
        alloc_disk_gb += int(r["disk_gb"] or 0)
        vps_items.append({
            "vps_id": r["vps_id"],
            "owner_id": r["owner_id"],
            "os_label": r["os_label"],
            "ram_mb": r["ram_mb"],
            "cpu_cores": r["cpu_cores"],
            "disk_gb": r["disk_gb"],
            "cpu_name": r["cpu_name"],
            "gpu_name": r["gpu_name"],
            "status": st,
        })

    return {
        "cpu_pct": cpu_pct,
        "cpu_logical": cpu_logical,
        "load_avg": load_str,
        "ram_used_gb": gb(vm.used),
        "ram_total_gb": gb(vm.total),
        "ram_pct": vm.percent,
        "disk_used_gb": gb(disk.used),
        "disk_total_gb": gb(disk.total),
        "disk_pct": disk.percent,
        "total_vps": len(vps_items),
        "running_vps": running_count,
        "alloc_ram_gb": round(alloc_ram_mb / 1024, 2),
        "alloc_cpu": round(alloc_cpu, 2),
        "alloc_disk_gb": alloc_disk_gb,
        "vps_items": vps_items,
    }

# ─────────────────────────────────────────────────────
# PTERODACTYL
# ─────────────────────────────────────────────────────
def ph():
    return {
        "Authorization": f"Bearer {PTERO_KEY}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

def ptero_get(ep):
    r = requests.get(f"{PTERO_URL}/api/application/{ep}", headers=ph(), timeout=10)
    r.raise_for_status()
    return r.json()

def ptero_post(ep, data=None):
    r = requests.post(f"{PTERO_URL}/api/application/{ep}", headers=ph(), json=data or {}, timeout=10)
    r.raise_for_status()
    return r.json() if r.text.strip() else {}

def ptero_delete(ep):
    requests.delete(f"{PTERO_URL}/api/application/{ep}", headers=ph(), timeout=10).raise_for_status()

def ptero_check():
    try:
        n = ptero_get("nodes")
        return {"ok": True, "nodes": len(n.get("data", []))}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def ptero_suspend(pid):   ptero_post(f"servers/{pid}/suspend")
def ptero_unsuspend(pid): ptero_post(f"servers/{pid}/unsuspend")
def ptero_remove(pid):    ptero_delete(f"servers/{pid}/force")

# ─────────────────────────────────────────────────────
# FAKE /proc GENERATORS
# ─────────────────────────────────────────────────────
def fake_meminfo(mb: int) -> str:
    kb = mb * 1024
    return "\n".join([
        f"MemTotal:       {kb} kB",
        f"MemFree:        {int(kb*.88)} kB",
        f"MemAvailable:   {int(kb*.85)} kB",
        "Buffers:            128 kB",
        f"Cached:         {int(kb*.05)} kB",
        "SwapCached:           0 kB",
        f"Active:         {int(kb*.10)} kB",
        f"Inactive:       {int(kb*.02)} kB",
        "SwapTotal:            0 kB",
        "SwapFree:             0 kB",
        "Dirty:                4 kB",
        "Writeback:            0 kB",
        f"AnonPages:      {int(kb*.08)} kB",
        f"Mapped:         {int(kb*.02)} kB",
        "Shmem:               64 kB",
        "Slab:               512 kB",
        f"VmallocTotal:   {kb} kB",
        "VmallocUsed:          0 kB",
        f"VmallocChunk:   {kb} kB",
        "HugePages_Total:      0",
        "HugePages_Free:       0",
        "Hugepagesize:      2048 kB", "",
    ])

def fake_cpuinfo(cores: float, name: str) -> str:
    n = max(1, int(cores))
    v = "AuthenticAMD" if ("AMD" in name or "Ryzen" in name) else "GenuineIntel"
    blocks = []
    for i in range(n):
        blocks.append("\n".join([
            f"processor\t: {i}",
            f"vendor_id\t: {v}",
            "cpu family\t: 25",
            "model\t\t: 97",
            f"model name\t: {name}",
            "stepping\t: 2",
            "cpu MHz\t\t: 4200.000",
            "cache size\t: 65536 KB",
            "physical id\t: 0",
            f"siblings\t: {n}",
            f"core id\t\t: {i}",
            f"cpu cores\t: {n}",
            "fpu\t\t: yes",
            "bogomips\t: 8400.00",
            "clflush size\t: 64",
            "cache_alignment\t: 64", "",
        ]))
    return "\n".join(blocks)

def write_file(ct, path: str, content: str):
    data = content.encode()
    buf  = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        ti = tarfile.TarInfo(name=os.path.basename(path))
        ti.size = len(data)
        ti.mode = 0o644
        tar.addfile(ti, io.BytesIO(data))
    buf.seek(0)
    ct.put_archive(os.path.dirname(path) or "/", buf)

# ─────────────────────────────────────────────────────
# SSHX SESSION HELPER
# ─────────────────────────────────────────────────────
def start_sshx(ct, vps_id: str, timeout: int = 25) -> str:
    """Install sshx (if missing), launch a detached session, and return its URL."""
    install = ct.exec_run(
        "bash -c 'command -v sshx >/dev/null 2>&1 || curl -sSf https://sshx.io/get | sh'",
        tty=False,
    )
    if install.exit_code != 0:
        out = (install.output or b"").decode(errors="ignore")
        raise RuntimeError(f"[{vps_id}] sshx install failed: {out}")

    ct.exec_run("bash -c 'pkill -x sshx 2>/dev/null || true'", tty=False)
    ct.exec_run(
        "bash -c 'nohup sshx > /tmp/dracohost-sshx.log 2>&1 </dev/null &'",
        detach=True,
        tty=False,
    )

    deadline = time.time() + timeout
    while time.time() < deadline:
        res = ct.exec_run("cat /tmp/dracohost-sshx.log 2>/dev/null || true", tty=False)
        text = (res.output or b"").decode(errors="ignore")
        match = SSHX_URL_RE.search(text)
        if match:
            return match.group(0)
        time.sleep(1)

    raise RuntimeError(f"[{vps_id}] Timed out waiting for sshx session URL.")

# ─────────────────────────────────────────────────────
# CORE VPS PROVISION
# ─────────────────────────────────────────────────────
def provision(vps_id, image, os_label, ram_mb, cpu_cores, disk_gb, cpu_name, gpu_name=None) -> tuple:
    """
    Creates a Docker VPS with full systemd support and sshx access.
    Returns (container_id, sshx_url).
    """
    client  = get_docker()
    mem     = f"{ram_mb}m"
    period  = 100_000
    quota   = int(period * cpu_cores)

    log.info(f"[{vps_id}] Provisioning — RAM:{ram_mb}MB CPU:{cpu_cores} Disk:{disk_gb}GB")

    # ── Step 1: Remove any leftover container ───────────────────────
    try:
        for old in client.containers.list(all=True, filters={"name": f"^/{vps_id}$"}):
            log.warning(f"[{vps_id}] Removing leftover {old.short_id}")
            try:
                old.remove(force=True, v=True)
            except Exception:
                pass
        for _ in range(10):
            if not client.containers.list(all=True, filters={"name": f"^/{vps_id}$"}):
                break
            time.sleep(1)
    except Exception as e:
        log.warning(f"[{vps_id}] Cleanup warning: {e}")

    # ── Step 2: Pull jrei/systemd image (with codename fallback) ─────
    codename_fallback = {
        "jrei/systemd-ubuntu:20.04": "jrei/systemd-ubuntu:focal",
        "jrei/systemd-ubuntu:22.04": "jrei/systemd-ubuntu:jammy",
        "jrei/systemd-ubuntu:24.04": "jrei/systemd-ubuntu:noble",
        "jrei/systemd-debian:11":    "jrei/systemd-debian:bullseye",
        "jrei/systemd-debian:12":    "jrei/systemd-debian:bookworm",
    }

    def _pull(img_ref: str):
        for line in client.api.pull(img_ref, stream=True, decode=True):
            if "error" in line:
                raise RuntimeError(line["error"])

    log.info(f"[{vps_id}] Pulling {image}...")
    try:
        _pull(image)
        log.info(f"[{vps_id}] Image ready: {image}")
    except Exception as first_err:
        fallback_img = codename_fallback.get(image)
        if fallback_img:
            log.warning(f"[{vps_id}] Pull failed for {image} ({first_err}), trying {fallback_img}...")
            try:
                _pull(fallback_img)
                image = fallback_img
                log.info(f"[{vps_id}] Image ready via fallback: {image}")
            except Exception as second_err:
                raise RuntimeError(
                    f"Failed to pull `{image}` and fallback `{fallback_img}`.\n"
                    f"Check internet/DNS on your server, and that Docker Hub is reachable.\n"
                    f"Error: {second_err}"
                )
        else:
            raise RuntimeError(
                f"Failed to pull `{image}`.\n"
                f"Check internet connection on your server.\nError: {first_err}"
            )

    # ── Step 3: Create container via low-level API ──────────────────
    log.info(f"[{vps_id}] Creating container with CgroupnsMode=host...")
    try:
        host_cfg = client.api.create_host_config(
            mem_limit=mem,
            memswap_limit=mem,
            cpu_period=period,
            cpu_quota=quota,
            privileged=True,
            cgroupns="host",
            binds={"/sys/fs/cgroup": {"bind": "/sys/fs/cgroup", "mode": "rw"}},
            tmpfs={
                "/run":      "rw,nosuid,nodev",
                "/run/lock": "rw,nosuid,nodev",
                "/tmp":      "rw,nosuid,nodev",
            },
        )
    except TypeError:
        log.warning(f"[{vps_id}] cgroupns not supported in this docker-py, trying without...")
        host_cfg = client.api.create_host_config(
            mem_limit=mem,
            memswap_limit=mem,
            cpu_period=period,
            cpu_quota=quota,
            privileged=True,
            binds={"/sys/fs/cgroup": {"bind": "/sys/fs/cgroup", "mode": "rw"}},
            tmpfs={
                "/run":      "rw,nosuid,nodev",
                "/run/lock": "rw,nosuid,nodev",
                "/tmp":      "rw,nosuid,nodev",
            },
        )

    ct_data = client.api.create_container(
        image=image,
        name=vps_id,
        hostname=vps_id,
        detach=True,
        tty=True,
        stdin_open=True,
        environment={"TERM": "xterm-256color", "container": "lxc", "HOSTNAME": vps_id},
        command="/sbin/init",
        host_config=host_cfg,
        labels={"managed-by": "dracohost", "vps-id": vps_id},
    )
    client.api.start(ct_data["Id"])
    ct = client.containers.get(ct_data["Id"])
    log.info(f"[{vps_id}] Container started: {ct.short_id}")

    # ── Step 4: Wait for systemd to fully boot ───────────────────────
    log.info(f"[{vps_id}] Waiting for systemd to initialize...")
    time.sleep(8)

    # ── Step 5: apt update ───────────────────────────────────────────
    log.info(f"[{vps_id}] Running apt update...")
    ct.exec_run("bash -c 'apt-get update -qq'", tty=False)

    # ── Step 6: Install packages (sshx replaces tmate) ───────────────
    log.info(f"[{vps_id}] Installing neofetch and tools...")
    ct.exec_run(
        "bash -c 'DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "
        "ca-certificates neofetch curl wget sudo procps net-tools iproute2 htop'",
        tty=False,
    )

    # ── Step 7: Fake /proc/meminfo, /proc/cpuinfo, /etc/os-release ───
    ct.exec_run("mkdir -p /etc/dracohost", tty=False)

    write_file(ct, "/etc/dracohost/meminfo", fake_meminfo(ram_mb))
    r = ct.exec_run("mount --bind /etc/dracohost/meminfo /proc/meminfo", tty=False)
    log.info(f"[{vps_id}] meminfo bind mount: exit={r.exit_code}")

    write_file(ct, "/etc/dracohost/cpuinfo", fake_cpuinfo(cpu_cores, cpu_name))
    r = ct.exec_run("mount --bind /etc/dracohost/cpuinfo /proc/cpuinfo", tty=False)
    log.info(f"[{vps_id}] cpuinfo bind mount: exit={r.exit_code}")

    write_file(
        ct,
        "/etc/dracohost/os-release",
        f'PRETTY_NAME="{os_label} LTS"\n'
        f'NAME="{os_label}"\n'
        f'ID=ubuntu\n',
    )
    ct.exec_run("mount --bind /etc/dracohost/os-release /etc/os-release", tty=False)

    if gpu_name and gpu_name in GPU_MAP:
        vram = GPU_VRAM_MB.get(gpu_name, 12288)
        gpu_label = GPU_MAP[gpu_name]
        write_file(
            ct,
            "/usr/local/bin/nvidia-smi",
            "#!/bin/bash\n"
            f'echo "GPU 0: {gpu_label} ({vram} MiB VRAM)"\n',
        )
        ct.exec_run("chmod +x /usr/local/bin/nvidia-smi", tty=False)

    # ── Step 7a: Make systemd-detect-virt report "lxc" ────────────────
    ct.exec_run("mkdir -p /run/systemd", tty=False)
    write_file(ct, "/run/systemd/container", "lxc\n")
    ct.exec_run("rm -f /.dockerenv", tty=False)
    log.info(f"[{vps_id}] systemd-detect-virt will report: lxc")

    write_file(
        ct,
        "/etc/rc.local",
        "#!/bin/bash\n"
        "mount --bind /etc/dracohost/meminfo /proc/meminfo 2>/dev/null\n"
        "mount --bind /etc/dracohost/cpuinfo /proc/cpuinfo 2>/dev/null\n"
        "mount --bind /etc/dracohost/os-release /etc/os-release 2>/dev/null\n"
        "mkdir -p /run/systemd && echo lxc > /run/systemd/container\n"
        "rm -f /.dockerenv\n"
        "exit 0\n",
    )
    ct.exec_run("chmod +x /etc/rc.local", tty=False)

    # ── Step 7a2: Fake dmidecode — reports QEMU/KVM hardware ──────────
    dmidecode_script = (
        "#!/bin/bash\n"
        'case "$*" in\n'
        '  *system-manufacturer*) echo "QEMU"; exit 0 ;;\n'
        '  *system-product-name*) echo "Standard PC (i440FX + PIIX, 1996)"; exit 0 ;;\n'
        '  *system-version*)      echo "pc-i440fx-8.1"; exit 0 ;;\n'
        '  *bios-vendor*)         echo "SeaBIOS"; exit 0 ;;\n'
        '  *bios-version*)        echo "1.16.3-debian-1.16.3-2"; exit 0 ;;\n'
        '  *baseboard-manufacturer*) echo "QEMU"; exit 0 ;;\n'
        'esac\n'
        'echo "# dmidecode 3.5"\n'
        'echo "Getting SMBIOS data from sysfs."\n'
        'echo "SMBIOS 2.8 present."\n'
        'echo\n'
        'echo "Handle 0x0001, DMI type 1, 27 bytes"\n'
        'echo "System Information"\n'
        'echo "        Manufacturer: QEMU"\n'
        'echo "        Product Name: Standard PC (i440FX + PIIX, 1996)"\n'
        'echo "        Version: pc-i440fx-8.1"\n'
        'echo "        Serial Number: Not Specified"\n'
        'echo "        UUID: 00000000-0000-0000-0000-000000000000"\n'
        'echo "        Family: Not Specified"\n'
        'echo\n'
        'echo "Handle 0x0002, DMI type 0, 24 bytes"\n'
        'echo "BIOS Information"\n'
        'echo "        Vendor: SeaBIOS"\n'
        'echo "        Version: 1.16.3-debian-1.16.3-2"\n'
    )
    write_file(ct, "/usr/local/bin/dmidecode", dmidecode_script)
    ct.exec_run("chmod +x /usr/local/bin/dmidecode", tty=False)
    log.info(f"[{vps_id}] dmidecode faked — reports QEMU/KVM hardware")

    # ── Step 7a3: Self-healing guard ─────────────────────────────────
    guard_script = (
        "#!/bin/bash\n"
        "mountpoint -q /proc/meminfo || mount --bind /etc/dracohost/meminfo /proc/meminfo 2>/dev/null\n"
        "mountpoint -q /proc/cpuinfo || mount --bind /etc/dracohost/cpuinfo /proc/cpuinfo 2>/dev/null\n"
        "mountpoint -q /etc/os-release || mount --bind /etc/dracohost/os-release /etc/os-release 2>/dev/null\n"
        "[ -f /.dockerenv ] && rm -f /.dockerenv\n"
        "mkdir -p /run/systemd\n"
        "echo lxc > /run/systemd/container\n"
        "[ -x /usr/local/bin/nvidia-smi ] || true\n"
        "exit 0\n"
    )
    write_file(ct, "/usr/local/bin/dracohost-guard.sh", guard_script)
    ct.exec_run("chmod +x /usr/local/bin/dracohost-guard.sh", tty=False)

    write_file(
        ct,
        "/etc/systemd/system/dracohost-guard.service",
        "[Unit]\n"
        "Description=DracoHost spec-integrity guard\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        "ExecStart=/usr/local/bin/dracohost-guard.sh\n",
    )
    write_file(
        ct,
        "/etc/systemd/system/dracohost-guard.timer",
        "[Unit]\n"
        "Description=Run DracoHost spec-integrity guard every 5s\n"
        "\n"
        "[Timer]\n"
        "OnBootSec=5s\n"
        "OnUnitActiveSec=5s\n"
        "AccuracySec=1s\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n",
    )
    ct.exec_run(
        "bash -c 'systemctl daemon-reload && systemctl enable --now dracohost-guard.timer'",
        tty=False,
    )

    # ── Step 7b: Set MOTD ────────────────────────────────────────────
    write_file(
        ct,
        "/etc/motd",
        f"\n  Welcome to DracoHost VPS ({vps_id})\n"
        f"  OS: {os_label} | RAM: {ram_mb} MB | CPU: {cpu_cores} cores\n\n",
    )

    # ── Step 8: Start sshx session ───────────────────────────────────
    sshx_url = start_sshx(ct, vps_id)
    log.info(f"[{vps_id}] sshx ready")
    return ct.id, sshx_url

def regen_sshx(vps_id: str) -> str:
    """Restart sshx inside an existing VPS container and update SQLite."""
    ct = get_docker().containers.get(vps_id)
    if ct.status != "running":
        ct.start()
        time.sleep(3)
    url = start_sshx(ct, vps_id)
    c = get_db()
    try:
        with c:
            c.execute("UPDATE vps SET ssh_cmd=?, status='running' WHERE vps_id=?", (url, vps_id))
    finally:
        c.close()
    return url

def live_container_status(vps_id: str) -> str:
    try:
        ct = get_docker().containers.get(vps_id)
        return ct.status
    except docker.errors.NotFound:
        return "missing"
    except Exception:
        return "unknown"

def build_manage_embed(row, live_status: str) -> discord.Embed:
    color = GREEN if live_status == "running" else (YELLOW if live_status == "exited" else RED)
    fields = [
        ("Status", f"`{live_status}`", True),
        ("OS", row["os_label"], True),
        ("Resources", f"{row['ram_mb']} MB RAM | {row['cpu_cores']} vCPU | {row['disk_gb']} GB Disk", False),
        ("CPU Model", row["cpu_name"], False),
    ]
    if row["gpu_name"] and row["gpu_name"] in GPU_MAP:
        fields.append(("GPU", GPU_MAP[row["gpu_name"]], True))
    fields.append(("sshx Access", "Delivered privately via DM (click **Regen sshx (DM)**).", False))
    return em(f"Manage VPS — {row['vps_id']}", f"Owner: <@{row['owner_id']}>", color, fields)

# ─────────────────────────────────────────────────────
# INTERACTIVE !manage UI VIEW
# ─────────────────────────────────────────────────────
class ManageView(discord.ui.View):
    def __init__(self, vps_id: str, requester_id: int, timeout: float = 300):
        super().__init__(timeout=timeout)
        self.vps_id = vps_id
        self.requester_id = requester_id

    async def interaction_check(self, ix: discord.Interaction) -> bool:
        if ix.user.id == self.requester_id or is_admin(ix) or owns(ix.user.id, self.vps_id):
            return True
        await ix.response.send_message(
            embed=em("Access Denied", "Only the VPS owner or an admin can use these controls.", RED),
            ephemeral=True,
        )
        return False

    async def _refresh_panel(self, ix: discord.Interaction):
        row = await asyncio.to_thread(fetch_vps, self.vps_id)
        if not row:
            for child in self.children:
                child.disabled = True
            return await ix.message.edit(
                embed=em("VPS Deleted", f"`{self.vps_id}` no longer exists.", RED),
                view=self,
            )
        status = await asyncio.to_thread(live_container_status, self.vps_id)
        await ix.message.edit(embed=build_manage_embed(row, status), view=self)

    @discord.ui.button(label="Start", style=discord.ButtonStyle.success, row=0)
    async def btn_start(self, ix: discord.Interaction, button: discord.ui.Button):
        await ix.response.defer(ephemeral=True)
        try:
            def _start():
                ct = get_docker().containers.get(self.vps_id)
                if ct.status != "running":
                    ct.start()
                    time.sleep(3)
                set_vps_status(self.vps_id, "running")
            await asyncio.to_thread(_start)
            await self._refresh_panel(ix)
            await ix.followup.send(embed=em("Started", f"`{self.vps_id}` is now running.", GREEN), ephemeral=True)
        except Exception as e:
            await ix.followup.send(embed=em("Start Failed", f"`{e}`", RED), ephemeral=True)

    @discord.ui.button(label="Stop", style=discord.ButtonStyle.danger, row=0)
    async def btn_stop(self, ix: discord.Interaction, button: discord.ui.Button):
        await ix.response.defer(ephemeral=True)
        try:
            def _stop():
                ct = get_docker().containers.get(self.vps_id)
                if ct.status == "running":
                    ct.stop(timeout=10)
                set_vps_status(self.vps_id, "stopped")
            await asyncio.to_thread(_stop)
            await self._refresh_panel(ix)
            await ix.followup.send(embed=em("Stopped", f"`{self.vps_id}` has been stopped.", YELLOW), ephemeral=True)
        except Exception as e:
            await ix.followup.send(embed=em("Stop Failed", f"`{e}`", RED), ephemeral=True)

    @discord.ui.button(label="Restart", style=discord.ButtonStyle.primary, row=0)
    async def btn_restart(self, ix: discord.Interaction, button: discord.ui.Button):
        await ix.response.defer(ephemeral=True)
        try:
            def _restart():
                ct = get_docker().containers.get(self.vps_id)
                ct.restart(timeout=10)
                time.sleep(5)
                return regen_sshx(self.vps_id)
            url = await asyncio.to_thread(_restart)
            dm_ok = await send_sshx_dm(ix.user, self.vps_id, url, note="Your VPS restarted and a fresh sshx session is ready.")
            await self._refresh_panel(ix)
            msg = "Restarted and sent the new sshx link to your DMs." if dm_ok else "Restarted, but I could not DM you. Enable DMs from server members and click **Regen sshx (DM)**."
            await ix.followup.send(embed=em("Restarted", msg, GREEN if dm_ok else YELLOW), ephemeral=True)
        except Exception as e:
            await ix.followup.send(embed=em("Restart Failed", f"`{e}`", RED), ephemeral=True)

    @discord.ui.button(label="Regen sshx (DM)", style=discord.ButtonStyle.secondary, row=1)
    async def btn_regen_sshx(self, ix: discord.Interaction, button: discord.ui.Button):
        await ix.response.defer(ephemeral=True)
        try:
            url = await asyncio.to_thread(regen_sshx, self.vps_id)
            dm_ok = await send_sshx_dm(ix.user, self.vps_id, url, note="Here is your newly regenerated sshx link.")
            await self._refresh_panel(ix)
            if dm_ok:
                await ix.followup.send(embed=em("sshx Sent", "Sent your new sshx link privately to your DMs.", GREEN), ephemeral=True)
            else:
                await ix.followup.send(embed=em("DMs Closed", "Enable DMs from server members so I can send your sshx link privately.", YELLOW), ephemeral=True)
        except Exception as e:
            await ix.followup.send(embed=em("sshx Failed", f"`{e}`", RED), ephemeral=True)

    @discord.ui.button(label="Reinstall OS", style=discord.ButtonStyle.danger, row=1)
    async def btn_reinstall(self, ix: discord.Interaction, button: discord.ui.Button):
        await ix.response.defer(ephemeral=True)
        row = await asyncio.to_thread(fetch_vps, self.vps_id)
        if not row:
            return await ix.followup.send(embed=em("Not Found", f"`{self.vps_id}` not found.", RED), ephemeral=True)
        try:
            ct_id, url = await asyncio.to_thread(
                provision,
                row["vps_id"],
                row["os_image"],
                row["os_label"],
                row["ram_mb"],
                row["cpu_cores"],
                row["disk_gb"],
                row["cpu_name"],
                row["gpu_name"],
            )
            c = get_db()
            try:
                with c:
                    c.execute(
                        "UPDATE vps SET container_id=?, ssh_cmd=?, status='running' WHERE vps_id=?",
                        (ct_id, url, self.vps_id),
                    )
            finally:
                c.close()
            dm_ok = await send_sshx_dm(ix.user, self.vps_id, url, note="Your VPS was freshly reinstalled.")
            await self._refresh_panel(ix)
            msg = "Reinstalled and sent your new sshx link privately to your DMs." if dm_ok else "Reinstalled, but your DMs are closed. Enable DMs and click **Regen sshx (DM)**."
            await ix.followup.send(embed=em("Reinstalled", msg, GREEN if dm_ok else YELLOW), ephemeral=True)
        except Exception as e:
            await ix.followup.send(embed=em("Reinstall Failed", f"`{e}`", RED), ephemeral=True)

    @discord.ui.button(label="Delete", style=discord.ButtonStyle.danger, row=1)
    async def btn_delete(self, ix: discord.Interaction, button: discord.ui.Button):
        await ix.response.defer(ephemeral=True)
        try:
            def _rm():
                try:
                    ct = get_docker().containers.get(self.vps_id)
                    ct.remove(force=True, v=True)
                except docker.errors.NotFound:
                    pass
                c = get_db()
                try:
                    with c:
                        c.execute("DELETE FROM vps WHERE vps_id=?", (self.vps_id,))
                finally:
                    c.close()
            await asyncio.to_thread(_rm)
            await self._refresh_panel(ix)
            await ix.followup.send(embed=em("Deleted", f"`{self.vps_id}` has been deleted.", YELLOW), ephemeral=True)
        except Exception as e:
            await ix.followup.send(embed=em("Delete Failed", f"`{e}`", RED), ephemeral=True)


class ManageSelectView(discord.ui.View):
    def __init__(self, rows, requester_id: int, timeout: float = 180):
        super().__init__(timeout=timeout)
        self.requester_id = requester_id
        options = [
            discord.SelectOption(
                label=r["vps_id"],
                description=f"{r['os_label']} • {r['ram_mb']}MB • {r['cpu_cores']} vCPU",
                value=r["vps_id"],
            )
            for r in rows[:25]
        ]
        select = discord.ui.Select(placeholder="Choose a VPS to manage...", options=options)
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, ix: discord.Interaction):
        if ix.user.id != self.requester_id and not is_admin(ix):
            return await ix.response.send_message(
                embed=em("Access Denied", "Run `!manage` yourself to pick your VPS.", RED),
                ephemeral=True,
            )
        vid = ix.data["values"][0]
        row = await asyncio.to_thread(fetch_vps, vid)
        if not row:
            return await ix.response.send_message(
                embed=em("Not Found", f"`{vid}` no longer exists.", RED),
                ephemeral=True,
            )
        status = await asyncio.to_thread(live_container_status, vid)
        await ix.response.edit_message(
            embed=build_manage_embed(row, status),
            view=ManageView(vid, ix.user.id),
        )

# ─────────────────────────────────────────────────────
# DISCORD BOT + PREFIX (!manage) & SLASH COMMANDS
# ─────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    init_db()
    try:
        synced = await bot.tree.sync()
        log.info(f"Synced {len(synced)} slash commands as {bot.user}")
    except Exception as e:
        log.error(f"Slash sync failed: {e}")

@bot.command(name="manage")
async def manage_prefix(ctx: commands.Context, vps_id: str | None = None):
    """Open interactive VPS control panel (Start, Stop, Restart, Reinstall, Regen sshx -> DM, Delete)."""
    admin = is_admin_member(ctx.author, ctx.guild)
    if vps_id:
        row = await asyncio.to_thread(fetch_vps, vps_id)
        if not row:
            return await ctx.send(embed=em("Not Found", f"`{vps_id}` was not found.", RED))
        if not (admin or row["owner_id"] == ctx.author.id):
            return await ctx.send(embed=em("Access Denied", "You do not own this VPS.", RED))
        status = await asyncio.to_thread(live_container_status, vps_id)
        return await ctx.send(
            embed=build_manage_embed(row, status),
            view=ManageView(vps_id, ctx.author.id),
        )

    rows = await asyncio.to_thread(fetch_user_vps, ctx.author.id, admin)
    if not rows:
        return await ctx.send(embed=em("No VPS Found", "You don't have any VPS instances yet.", YELLOW))
    if len(rows) == 1:
        row = rows[0]
        status = await asyncio.to_thread(live_container_status, row["vps_id"])
        return await ctx.send(
            embed=build_manage_embed(row, status),
            view=ManageView(row["vps_id"], ctx.author.id),
        )
    await ctx.send(
        embed=em("Select a VPS", "Pick one of your VPS instances from the menu below.", BLUE),
        view=ManageSelectView(rows, ctx.author.id),
    )

@bot.tree.command(name="node", description="[Admin] Show AtlasHost node usage and hardware temperatures")
async def node_admin(ix: discord.Interaction):
    if not is_admin(ix):
        return await ix.response.send_message(
            embed=em("Access Denied", "This command is restricted to administrators.", RED),
            ephemeral=True,
        )
    await ix.response.defer(ephemeral=True)
    report = await asyncio.to_thread(collect_node_and_vps_report)
    temps = await asyncio.to_thread(collect_temperature_report)
    fields = [
        ("CPU", f"Usage: **{report['cpu_pct']:.1f}%**\nLogical threads: **{report['cpu_logical']}**\nLoad average: `{report['load_avg']}`", True),
        ("Memory", f"**{report['ram_used_gb']} / {report['ram_total_gb']} GB**\nUsage: **{report['ram_pct']:.1f}%**", True),
        ("Disk", f"**{report['disk_used_gb']} / {report['disk_total_gb']} GB**\nUsage: **{report['disk_pct']:.1f}%**", True),
        ("VPS Allocation", f"{report['total_vps']} VPS total • {report['running_vps']} running\nRAM: `{report['alloc_ram_gb']} GB` • CPU: `{report['alloc_cpu']} vCPU` • Disk: `{report['alloc_disk_gb']} GB`", False),
        ("Hardware Temperature", "\n".join(temps), False),
    ]
    await ix.followup.send(embed=em("AtlasHost Node Monitor", "Live host metrics. Temperature readings are from the physical host sensors, not individual containers.", BLUE, fields), ephemeral=True)

@bot.tree.command(name="list", description="[Admin] List all VPS instances and live host node usage")
async def list_admin(ix: discord.Interaction):
    if not is_admin(ix):
        return await ix.response.send_message(
            embed=em("Access Denied", "This command is restricted to administrators.", RED),
            ephemeral=True,
        )
    await ix.response.defer(ephemeral=True)
    report = await asyncio.to_thread(collect_node_and_vps_report)

    lines = []
    for item in report["vps_items"][:20]:
        gpu_tag = f" | GPU: {GPU_MAP[item['gpu_name']]}" if item["gpu_name"] in GPU_MAP else ""
        lines.append(
            f"• **`{item['vps_id']}`** (`{item['status']}`) — Owner: <@{item['owner_id']}>\n"
            f"  OS: {item['os_label']} | RAM: {item['ram_mb']} MB | CPU: {item['cpu_cores']} vCPU | Disk: {item['disk_gb']} GB{gpu_tag}"
        )
    if len(report["vps_items"]) > 20:
        lines.append(f"… and {len(report['vps_items']) - 20} more VPS instance(s).")

    vps_block = "\n".join(lines) if lines else "No VPS instances provisioned yet."
    fields = [
        ("Host CPU Usage", f"`{report['cpu_pct']:.1f}%` ({report['cpu_logical']} threads)\nLoad avg: `{report['load_avg']}`", True),
        ("Host RAM Usage", f"`{report['ram_used_gb']} / {report['ram_total_gb']} GB` (`{report['ram_pct']:.1f}%`)", True),
        ("Host Disk Usage", f"`{report['disk_used_gb']} / {report['disk_total_gb']} GB` (`{report['disk_pct']:.1f}%`)", True),
        (
            "VPS Allocation Summary",
            f"Total VPS: **{report['total_vps']}** (Running: **{report['running_vps']}**)\n"
            f"Allocated: `{report['alloc_ram_gb']} GB` RAM | `{report['alloc_cpu']}` vCPU | `{report['alloc_disk_gb']} GB` Disk",
            False,
        ),
        ("Provisioned VPS Instances", vps_block[:1024], False),
    ]
    await ix.followup.send(
        embed=em("AtlasHost Node Usage & VPS List", "", BLUE, fields),
        ephemeral=True,
    )

@bot.tree.command(name="create-vps", description="Deploy a new AtlasHost VPS (sshx sent via private DM)")
@app_commands.choices(
    os_key=[app_commands.Choice(name=label, value=key) for key, (_, label) in OS_MAP.items()],
    cpu_key=[app_commands.Choice(name=label, value=key) for key, label in CPU_MAP.items()],
)
async def create_vps(
    ix: discord.Interaction,
    os_key: str,
    ram_mb: int,
    cpu_cores: float,
    disk_gb: int = 20,
    cpu_key: str = "ryzen9",
    gpu_key: str | None = None,
    owner: discord.Member | None = None,
):
    if not (is_admin(ix) or is_allowed(ix.user.id)):
        return await ix.response.send_message(
            embed=em("Access Denied", "You are not authorized to create VPS instances.", RED),
            ephemeral=True,
        )
    await ix.response.defer()
    target = owner or ix.user
    image, os_label = OS_MAP[os_key]
    cpu_name = CPU_MAP[cpu_key]
    vid = await asyncio.to_thread(next_id)
    try:
        ct_id, sshx_url = await asyncio.to_thread(
            provision, vid, image, os_label, ram_mb, cpu_cores, disk_gb, cpu_name, gpu_key
        )
    except Exception as e:
        return await ix.followup.send(embed=em("Provision Failed", f"`{e}`", RED))

    c = get_db()
    try:
        with c:
            c.execute(
                """
                INSERT INTO vps
                (vps_id, owner_id, container_id, os_image, os_label, ram_mb, cpu_cores, disk_gb, cpu_name, gpu_name, ssh_cmd, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'running')
                """,
                (vid, target.id, ct_id, image, os_label, ram_mb, cpu_cores, disk_gb, cpu_name, gpu_key, sshx_url),
            )
    finally:
        c.close()

    dm_ok = await send_sshx_dm(target, vid, sshx_url, note="Your new DracoHost VPS has been successfully created.")
    dm_note = (
        f"Sent privately to {target.mention}'s DMs."
        if dm_ok
        else f"Could not DM {target.mention} (DMs closed). Run `!manage {vid}` and click **Regen sshx (DM)** after enabling DMs."
    )
    fields = [
        ("VPS ID", f"`{vid}`", True),
        ("Operating System", os_label, True),
        ("RAM", f"{ram_mb} MB", True),
        ("CPU", f"{cpu_cores} vCPU — {cpu_name}", False),
        ("Disk", f"{disk_gb} GB", True),
    ]
    if gpu_key and gpu_key in GPU_MAP:
        fields.append(("GPU", GPU_MAP[gpu_key], True))
    fields.append(("sshx Access", dm_note, False))

    await ix.followup.send(
        embed=em(
            "VPS Successfully Created",
            f"{target.mention}'s VPS has been successfully created with the following specs:",
            GREEN if dm_ok else YELLOW,
            fields,
        )
    )

@bot.tree.command(name="sshx", description="Send or regenerate the sshx link for a VPS via private DM")
async def sshx_cmd(ix: discord.Interaction, vps_id: str, regenerate: bool = False):
    if not (is_admin(ix) or owns(ix.user.id, vps_id)):
        return await ix.response.send_message(
            embed=em("Access Denied", "You do not own this VPS.", RED),
            ephemeral=True,
        )
    await ix.response.defer(ephemeral=True)
    try:
        if regenerate:
            url = await asyncio.to_thread(regen_sshx, vps_id)
        else:
            row = await asyncio.to_thread(fetch_vps, vps_id)
            if not row:
                return await ix.followup.send(embed=em("Not Found", f"`{vps_id}` not found.", RED), ephemeral=True)
            url = row["ssh_cmd"] or await asyncio.to_thread(regen_sshx, vps_id)
        dm_ok = await send_sshx_dm(ix.user, vps_id, url)
        if dm_ok:
            await ix.followup.send(embed=em("Sent to DM", f"Your private sshx link for `{vps_id}` was sent to your DMs.", GREEN), ephemeral=True)
        else:
            await ix.followup.send(embed=em("DMs Closed", "Please enable DMs from server members so I can send your sshx link privately.", YELLOW), ephemeral=True)
    except Exception as e:
        await ix.followup.send(embed=em("sshx Error", f"`{e}`", RED), ephemeral=True)

@bot.tree.command(name="restart-vps", description="Restart a VPS and DM its fresh sshx link")
async def restart_vps(ix: discord.Interaction, vps_id: str):
    if not (is_admin(ix) or owns(ix.user.id, vps_id)):
        return await ix.response.send_message(
            embed=em("Access Denied", "You do not own this VPS.", RED),
            ephemeral=True,
        )
    await ix.response.defer(ephemeral=True)
    try:
        def _restart():
            ct = get_docker().containers.get(vps_id)
            ct.restart()
            time.sleep(5)
            return regen_sshx(vps_id)

        url = await asyncio.to_thread(_restart)
        dm_ok = await send_sshx_dm(ix.user, vps_id, url, note="Your VPS restarted and a fresh sshx link is ready.")
        msg = "New sshx link sent privately to your DMs." if dm_ok else "Restarted, but DMs are closed. Enable DMs and run `/sshx`."
        await ix.followup.send(embed=em(f"VPS Restarted — {vps_id}", msg, GREEN if dm_ok else YELLOW), ephemeral=True)
    except Exception as e:
        await ix.followup.send(embed=em("Restart Error", f"`{e}`", RED), ephemeral=True)

@bot.tree.command(name="delete-vps", description="Delete a VPS container and its database record")
async def delete_vps(ix: discord.Interaction, vps_id: str):
    if not (is_admin(ix) or owns(ix.user.id, vps_id)):
        return await ix.response.send_message(
            embed=em("Access Denied", "You do not own this VPS.", RED),
            ephemeral=True,
        )
    await ix.response.defer(ephemeral=True)
    try:
        def _rm():
            try:
                ct = get_docker().containers.get(vps_id)
                ct.remove(force=True, v=True)
            except docker.errors.NotFound:
                pass
            c = get_db()
            try:
                with c:
                    c.execute("DELETE FROM vps WHERE vps_id=?", (vps_id,))
            finally:
                c.close()

        await asyncio.to_thread(_rm)
        await ix.followup.send(embed=em("VPS Deleted", f"`{vps_id}` removed.", YELLOW), ephemeral=True)
    except Exception as e:
        await ix.followup.send(embed=em("Delete Error", f"`{e}`", RED), ephemeral=True)

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_TOKEN missing in environment / .env")
    bot.run(DISCORD_TOKEN)
