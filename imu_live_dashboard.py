from __future__ import annotations

import csv
import io
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone

import paramiko
from flask import Flask, jsonify, render_template_string

JETSON_HOST = os.getenv("JETSON_HOST", "192.168.137.206")
JETSON_USER = os.getenv("JETSON_USER", "abaja")
JETSON_PASSWORD = os.getenv("JETSON_PASSWORD", "abaja")
JETSON_LOG_DIR = os.getenv("JETSON_LOG_DIR", "/home/abaja/imu_logger/logs")
JETSON_LOGGER_CMD = os.getenv(
    "JETSON_LOGGER_CMD",
    "nohup python3 /home/abaja/imu_logger/hwt605_logger.py --port /dev/ttyUSB0 --quiet > /home/abaja/imu_logger/logger.out 2>&1 &",
)

POLL_SECONDS = 0.8
MAX_POINTS = 180

app = Flask(__name__)

latest_lock = threading.Lock()
latest_sample: dict | None = None
history = {
    "t": deque(maxlen=MAX_POINTS),
    "roll": deque(maxlen=MAX_POINTS),
    "pitch": deque(maxlen=MAX_POINTS),
    "yaw": deque(maxlen=MAX_POINTS),
    "ax": deque(maxlen=MAX_POINTS),
    "ay": deque(maxlen=MAX_POINTS),
    "az": deque(maxlen=MAX_POINTS),
}


class JetsonSSH:
    def __init__(self) -> None:
        self.client: paramiko.SSHClient | None = None

    def connect(self) -> None:
        if self.client is not None:
            return
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            hostname=JETSON_HOST,
            username=JETSON_USER,
            password=JETSON_PASSWORD,
            timeout=8,
            look_for_keys=False,
            allow_agent=False,
        )
        self.client = client

    def run(self, cmd: str) -> str:
        self.connect()
        assert self.client is not None
        stdin, stdout, stderr = self.client.exec_command(cmd, timeout=8)
        out = stdout.read().decode("utf-8", errors="replace").strip()
        err = stderr.read().decode("utf-8", errors="replace").strip()
        if err and not out:
            raise RuntimeError(err)
        return out

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None


ssh = JetsonSSH()


def parse_csv_line(line: str) -> dict | None:
    if not line or line.startswith("timestamp_utc"):
        return None
    row = next(csv.reader(io.StringIO(line)))
    if len(row) < 11:
        return None
    return {
        "timestamp_utc": row[0],
        "roll_deg": float(row[1]),
        "pitch_deg": float(row[2]),
        "yaw_deg": float(row[3]),
        "ax_g": float(row[4]),
        "ay_g": float(row[5]),
        "az_g": float(row[6]),
        "gx_dps": float(row[7]),
        "gy_dps": float(row[8]),
        "gz_dps": float(row[9]),
        "temperature_c": float(row[10]),
    }


def append_history(sample: dict) -> None:
    t = datetime.now(timezone.utc).strftime("%H:%M:%S")
    history["t"].append(t)
    history["roll"].append(sample["roll_deg"])
    history["pitch"].append(sample["pitch_deg"])
    history["yaw"].append(sample["yaw_deg"])
    history["ax"].append(sample["ax_g"])
    history["ay"].append(sample["ay_g"])
    history["az"].append(sample["az_g"])


def fetch_latest_sample() -> dict | None:
    line = ssh.run(f"tail -n 1 {JETSON_LOG_DIR}/hwt605_$(date +%Y%m%d).csv")
    return parse_csv_line(line)


def start_logger_best_effort() -> None:
    # Ensure CH340 is not grabbed by brltty, then start logger.
    ssh.run(f"echo {JETSON_PASSWORD} | sudo -S pkill -9 brltty >/dev/null 2>&1 || true")
    ssh.run(JETSON_LOGGER_CMD)


def collector_loop() -> None:
    global latest_sample
    # Best effort start; dashboard still works if logger is already running.
    try:
        start_logger_best_effort()
    except Exception:
        pass

    while True:
        try:
            sample = fetch_latest_sample()
            if sample is not None:
                with latest_lock:
                    # Avoid duplicate redraws on identical timestamps.
                    if latest_sample is None or latest_sample.get("timestamp_utc") != sample.get("timestamp_utc"):
                        latest_sample = sample
                        append_history(sample)
        except Exception:
            ssh.close()
        time.sleep(POLL_SECONDS)


@app.get("/")
def index():
    return render_template_string(
        """
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>HWT605 Live Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    :root {
      --bg: #f5f8ff;
      --card: #ffffff;
      --ink: #0f172a;
      --muted: #475569;
      --accent: #0ea5e9;
      --accent-2: #f97316;
      --grid: #e2e8f0;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", "Trebuchet MS", sans-serif;
      color: var(--ink);
      background: radial-gradient(circle at 15% 10%, #dbeafe 0%, transparent 35%),
                  radial-gradient(circle at 85% 5%, #ffedd5 0%, transparent 35%),
                  var(--bg);
    }
    .wrap {
      max-width: 1200px;
      margin: 24px auto;
      padding: 0 16px;
      display: grid;
      gap: 16px;
    }
    .top {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }
    h1 { margin: 0; font-size: 1.4rem; }
    .status { color: var(--muted); font-size: 0.95rem; }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
    }
    .card {
      background: var(--card);
      border: 1px solid #dbe6ff;
      border-radius: 14px;
      padding: 12px;
      box-shadow: 0 6px 20px rgba(15, 23, 42, 0.06);
    }
    .label { font-size: 0.8rem; color: var(--muted); }
    .value { font-size: 1.4rem; font-weight: 700; }
    .chart {
      background: var(--card);
      border: 1px solid #dbe6ff;
      border-radius: 14px;
      padding: 12px;
      box-shadow: 0 6px 20px rgba(15, 23, 42, 0.06);
    }
    canvas { width: 100%; height: 320px; }
    .foot { color: var(--muted); font-size: 0.85rem; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <h1>HWT605 Live Stream</h1>
      <div class="status" id="status">Connecting...</div>
    </div>

    <div class="grid">
      <div class="card"><div class="label">Roll (deg)</div><div class="value" id="roll">-</div></div>
      <div class="card"><div class="label">Pitch (deg)</div><div class="value" id="pitch">-</div></div>
      <div class="card"><div class="label">Yaw (deg)</div><div class="value" id="yaw">-</div></div>
      <div class="card"><div class="label">Temp (C)</div><div class="value" id="temp">-</div></div>
      <div class="card"><div class="label">Acc X/Y/Z (g)</div><div class="value" id="acc">-</div></div>
      <div class="card"><div class="label">Gyro X/Y/Z (dps)</div><div class="value" id="gyro">-</div></div>
    </div>

    <div class="chart">
      <canvas id="attChart"></canvas>
    </div>

    <div class="foot">Source: Jetson {{host}} via SSH • Updated ~every {{poll}}s</div>
  </div>

<script>
const statusEl = document.getElementById('status');
const rollEl = document.getElementById('roll');
const pitchEl = document.getElementById('pitch');
const yawEl = document.getElementById('yaw');
const tempEl = document.getElementById('temp');
const accEl = document.getElementById('acc');
const gyroEl = document.getElementById('gyro');

const chart = new Chart(document.getElementById('attChart').getContext('2d'), {
  type: 'line',
  data: {
    labels: [],
    datasets: [
      { label: 'Roll', data: [], borderColor: '#0ea5e9', tension: 0.25, pointRadius: 0 },
      { label: 'Pitch', data: [], borderColor: '#f97316', tension: 0.25, pointRadius: 0 },
      { label: 'Yaw', data: [], borderColor: '#10b981', tension: 0.25, pointRadius: 0 }
    ]
  },
  options: {
    animation: false,
    responsive: true,
    maintainAspectRatio: false,
    scales: {
      x: { grid: { color: '#e2e8f0' } },
      y: { grid: { color: '#e2e8f0' } }
    }
  }
});

async function tick() {
  try {
    const r = await fetch('/api/latest');
    const j = await r.json();
    if (!j.ok) {
      statusEl.textContent = 'Waiting for data...';
      return;
    }

    const s = j.sample;
    statusEl.textContent = `Live • ${s.timestamp_utc}`;
    rollEl.textContent = s.roll_deg.toFixed(2);
    pitchEl.textContent = s.pitch_deg.toFixed(2);
    yawEl.textContent = s.yaw_deg.toFixed(2);
    tempEl.textContent = s.temperature_c.toFixed(2);
    accEl.textContent = `${s.ax_g.toFixed(3)} / ${s.ay_g.toFixed(3)} / ${s.az_g.toFixed(3)}`;
    gyroEl.textContent = `${s.gx_dps.toFixed(2)} / ${s.gy_dps.toFixed(2)} / ${s.gz_dps.toFixed(2)}`;

    chart.data.labels = j.history.t;
    chart.data.datasets[0].data = j.history.roll;
    chart.data.datasets[1].data = j.history.pitch;
    chart.data.datasets[2].data = j.history.yaw;
    chart.update();
  } catch (e) {
    statusEl.textContent = 'Connection retrying...';
  }
}

setInterval(tick, 800);
tick();
</script>
</body>
</html>
        """,
        host=JETSON_HOST,
        poll=POLL_SECONDS,
    )


@app.get("/api/latest")
def api_latest():
    with latest_lock:
        if latest_sample is None:
            return jsonify({"ok": False})
        h = {k: list(v) for k, v in history.items()}
        return jsonify({"ok": True, "sample": latest_sample, "history": h})


if __name__ == "__main__":
    collector = threading.Thread(target=collector_loop, daemon=True)
    collector.start()
    app.run(host="0.0.0.0", port=5050, debug=False)
