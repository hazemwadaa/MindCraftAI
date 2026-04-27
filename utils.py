import json
from datetime import timedelta
from pathlib import Path

_DEFAULT_CONFIG = {
    "settings": {
        "refresh_rate": 10,
        "history_hours": 6
    },
    "devices": [
        {
            "name": "Main Server",
            "ip": "192.168.1.10",
            "type": "server"
        },
        {
            "name": "Entrance Camera",
            "ip": "192.168.1.20",
            "type": "camera"
        }
    ]
}


def load_config(config_path: str = None):
    path = Path(config_path) if config_path else Path(__file__).with_name("devices.json")
    if path.exists() and path.stat().st_size > 0:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_DEFAULT_CONFIG, indent=2), encoding="utf-8")
    return _DEFAULT_CONFIG.copy()


def format_duration(duration_seconds):
    if duration_seconds is None:
        return "—"
    try:
        seconds = int(duration_seconds)
    except (TypeError, ValueError):
        return "—"
    if seconds < 0:
        seconds = 0

    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if seconds or not parts:
        parts.append(f"{seconds}s")
    return " ".join(parts)


def status_emoji(status):
    return {
        "online": "🟢",
        "degraded": "🟡",
        "offline": "🔴",
    }.get(status, "⚪")


def severity_color(severity):
    return {
        "critical": "#ef4444",
        "warning": "#f59e0b",
        "info": "#3b82f6",
    }.get(severity, "#94a3b8")
