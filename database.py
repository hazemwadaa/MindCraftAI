import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).with_name("netwatch.db")


def _get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_tables():
    with _get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS metrics (
                timestamp TEXT NOT NULL,
                device_name TEXT NOT NULL,
                device_type TEXT,
                device_ip TEXT,
                status TEXT,
                cpu_percent REAL,
                ram_percent REAL,
                disk_percent REAL,
                latency_ms REAL,
                rtsp_available INTEGER,
                http_available INTEGER,
                uptime_seconds INTEGER,
                anomaly_flag INTEGER,
                anomaly_types TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                device_name TEXT,
                device_ip TEXT,
                alert_type TEXT,
                severity TEXT,
                message TEXT
            )
            """
        )
        conn.commit()


def init_database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _ensure_tables()


def _row_to_dict(row):
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def record_metrics(metrics):
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO metrics (
                timestamp, device_name, device_type, device_ip, status,
                cpu_percent, ram_percent, disk_percent, latency_ms,
                rtsp_available, http_available, uptime_seconds,
                anomaly_flag, anomaly_types
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                metrics.get("timestamp"),
                metrics.get("device_name"),
                metrics.get("device_type"),
                metrics.get("device_ip"),
                metrics.get("status"),
                metrics.get("cpu_percent"),
                metrics.get("ram_percent"),
                metrics.get("disk_percent"),
                metrics.get("latency_ms"),
                int(metrics.get("rtsp_available")) if metrics.get("rtsp_available") is not None else None,
                int(metrics.get("http_available")) if metrics.get("http_available") is not None else None,
                metrics.get("uptime_seconds"),
                int(metrics.get("anomaly_flag", 0)),
                metrics.get("anomaly_types"),
            ),
        )
        conn.commit()


def add_alert(device_name, device_ip, alert_type, severity, message, timestamp=None):
    timestamp = timestamp or datetime.utcnow().isoformat()
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO alerts (
                timestamp, device_name, device_ip, alert_type, severity, message
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (timestamp, device_name, device_ip, alert_type, severity, message),
        )
        conn.commit()


def get_latest_metrics():
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM metrics AS m1
            WHERE timestamp = (
                SELECT MAX(timestamp)
                FROM metrics AS m2
                WHERE m2.device_name = m1.device_name
            )
            ORDER BY device_name
            """
        ).fetchall()
        if not rows:
            return []
        return [_row_to_dict(row) for row in rows]


def get_all_device_history(hours=6):
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM metrics
            WHERE timestamp >= ?
            ORDER BY timestamp ASC
            """,
            (cutoff.isoformat(),),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]


def get_recent_alerts(limit=50):
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM alerts
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]


def get_alert_counts(hours=24):
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT severity, COUNT(*) AS count
            FROM alerts
            WHERE timestamp >= ?
            GROUP BY severity
            """,
            (cutoff.isoformat(),),
        ).fetchall()
        return {row["severity"]: row["count"] for row in rows}


def get_uptime_percentage(device_name, hours=24):
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    with _get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'online' THEN 1 ELSE 0 END) AS online
            FROM metrics
            WHERE device_name = ?
              AND timestamp >= ?
            """,
            (device_name, cutoff.isoformat()),
        ).fetchone()
        total = row["total"] or 0
        online = row["online"] or 0
        return round((online / total) * 100, 1) if total else 0.0
