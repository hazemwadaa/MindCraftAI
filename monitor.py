import random
import threading
import time
from datetime import datetime

import database as db
from utils import load_config

_monitor_thread = None
_monitor_lock = threading.Lock()


def start_monitoring(poll_interval=10):
    global _monitor_thread
    if _monitor_thread and _monitor_thread.is_alive():
        return

    _monitor_thread = threading.Thread(target=_monitor_loop, args=(poll_interval,), daemon=True)
    _monitor_thread.start()


def _monitor_loop(poll_interval):
    db.init_database()
    uptime_seconds = {}

    while True:
        config = load_config()
        devices = config.get("devices", [])
        now = datetime.utcnow().replace(microsecond=0).isoformat()

        for device in devices:
            name = device.get("name")
            ip = device.get("ip")
            device_type = device.get("device_type") or device.get("type") or "server"

            metric = _simulate_device(device_type)
            uptime_seconds[name] = uptime_seconds.get(name, 0) + (poll_interval if metric["status"] == "online" else 0)

            row = {
                "timestamp": now,
                "device_name": name,
                "device_type": device_type,
                "device_ip": ip,
                "status": metric["status"],
                "cpu_percent": metric.get("cpu_percent"),
                "ram_percent": metric.get("ram_percent"),
                "disk_percent": metric.get("disk_percent"),
                "latency_ms": metric.get("latency_ms"),
                "rtsp_available": metric.get("rtsp_available"),
                "http_available": metric.get("http_available"),
                "uptime_seconds": uptime_seconds[name],
                "anomaly_flag": metric.get("anomaly_flag", 0),
                "anomaly_types": metric.get("anomaly_types"),
            }

            db.record_metrics(row)
            _emit_alerts(device, row)

        time.sleep(poll_interval)


def _simulate_device(device_type):
    status = "online"
    if device_type == "camera":
        latency = round(random.uniform(35, 240), 1)
        rtsp_available = random.choice([True, True, True, False])
        http_available = random.choice([True, True, True, False])

        if not rtsp_available or not http_available or latency > 180:
            status = "degraded"
        if random.random() < 0.08:
            status = "offline"

        anomaly = int(latency > 180 or not rtsp_available or not http_available)
        types = []
        if latency > 180:
            types.append("high latency")
        if not rtsp_available:
            types.append("rtsp failure")
        if not http_available:
            types.append("http failure")

        return {
            "status": status,
            "cpu_percent": None,
            "ram_percent": None,
            "disk_percent": None,
            "latency_ms": latency,
            "rtsp_available": rtsp_available,
            "http_available": http_available,
            "anomaly_flag": anomaly,
            "anomaly_types": ", ".join(types) if types else None,
        }

    cpu = round(random.uniform(10, 96), 1)
    ram = round(random.uniform(12, 94), 1)
    disk = round(random.uniform(35, 94), 1)
    latency = round(random.uniform(20, 210), 1)

    if cpu > 90 or ram > 90 or disk > 90 or latency > 180:
        status = "degraded"
    if random.random() < 0.05:
        status = "offline"

    anomaly = int(cpu > 90 or ram > 90 or disk > 90 or latency > 180)
    types = []
    if cpu > 90:
        types.append("high cpu")
    if ram > 90:
        types.append("high ram")
    if disk > 90:
        types.append("high disk")
    if latency > 180:
        types.append("high latency")

    return {
        "status": status,
        "cpu_percent": cpu,
        "ram_percent": ram,
        "disk_percent": disk,
        "latency_ms": latency,
        "rtsp_available": None,
        "http_available": None,
        "anomaly_flag": anomaly,
        "anomaly_types": ", ".join(types) if types else None,
    }


def _emit_alerts(device, row):
    severity = "info"
    message = None
    alert_type = "status"

    if row["status"] == "offline":
        severity = "critical"
        message = f"{device.get('name')} is offline"
        alert_type = "offline"
    elif row["status"] == "degraded":
        severity = "warning"
        if row["cpu_percent"] and row["cpu_percent"] > 90:
            message = f"{device.get('name')} CPU usage is critical ({row['cpu_percent']}%)"
            alert_type = "cpu"
        elif row["ram_percent"] and row["ram_percent"] > 90:
            message = f"{device.get('name')} RAM usage is critical ({row['ram_percent']}%)"
            alert_type = "memory"
        elif row["disk_percent"] and row["disk_percent"] > 90:
            message = f"{device.get('name')} disk usage is critical ({row['disk_percent']}%)"
            alert_type = "disk"
        elif row["latency_ms"] and row["latency_ms"] > 180:
            message = f"{device.get('name')} latency is high ({row['latency_ms']} ms)"
            alert_type = "latency"
        elif row.get("rtsp_available") is False or row.get("http_available") is False:
            message = f"{device.get('name')} video stream issue"
            alert_type = "stream"

    if message:
        db.add_alert(
            device_name=device.get("name"),
            device_ip=device.get("ip"),
            alert_type=alert_type,
            severity=severity,
            message=message,
            timestamp=row["timestamp"],
        )
