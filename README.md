# HWT605 IMU Logger & Live UI

This repository contains tools and documentation to read, log, and live-stream data from a WIT/HWT605 tilt sensor (IMU) connected to an NVIDIA Jetson via a CH340 USB-serial adapter.

Overview
- Logger: `hwt605_logger.py` — reads HWT605 binary frames from the serial port, decodes sensors (roll, pitch, yaw, accel, gyro, temperature) and writes timestamped CSV rows to daily files under `/home/abaja/imu_logger/logs/` on the Jetson.
- UI: `hwt605_ui.py` — Flask app that serves a live dashboard (Chart.js) and a small REST API (`/api/latest`) for the most recent sample and history.
- Watchdog: `imu_watchdog.sh` — helper script that kills `brltty`, rebinds the USB device if it disappears, and restarts the logger automatically.

Quick assumptions
- Jetson host: `192.168.137.206` (SSH user: `abaja`, password: `abaja`) — adapt to your network and credentials. Keep credentials secure.
- Typical device node: `/dev/ttyUSB0` (CH340/CH341 adapter). If you have a different node, pass it to the logger with `--port`.
- Logger and UI are installed on the Jetson under `/home/abaja/imu_logger/`.

Quick start (basic)
1. SSH to the Jetson:

```bash
ssh abaja@192.168.137.206
# password: abaja
```

2. Verify the IMU serial device is present:

```bash
ls -l /dev/ttyUSB* /dev/ttyACM* || echo "no ttyUSB found"
```

3. Start the logger (background):

```bash
cd /home/abaja/imu_logger
# use explicit port and baud if needed
nohup python3 hwt605_logger.py --port /dev/ttyUSB0 --baud 115200 > logger.out 2>&1 &
```

- The logger writes CSV files to `/home/abaja/imu_logger/logs/hwt605_YYYYMMDD.csv`.
- To stop: `pkill -f hwt605_logger.py` (or find the PID).

4. Start the live UI (background):

```bash
cd /home/abaja/imu_logger
nohup python3 hwt605_ui.py > ui.out 2>&1 &
```

- Open the dashboard in your browser: `http://192.168.137.206:5050/`.

Viewing the latest sample via curl (API)

```bash
curl -s http://192.168.137.206:5050/api/latest | jq .
```

This returns JSON with a `sample` object (latest row) and `history` arrays used by the chart.

CSV format (columns)
Each CSV row has the following columns (example order):

- `timestamp_utc` — ISO 8601 UTC timestamp
- `roll_deg`, `pitch_deg`, `yaw_deg` — angles in degrees
- `ax_g`, `ay_g`, `az_g` — accelerations in g
- `gx_dps`, `gy_dps`, `gz_dps` — gyroscope in degrees/second
- `temperature_c` — temperature in °C

Example CSV line:

```
2026-05-22T12:51:22.695Z,-70.664,-82.864,-39.177,0.99170,-0.11621,0.04150,0.000,0.000,0.000,180.82
```

Driver & common hardware issues
- No `/dev/ttyUSB*`: some Jetson images lack a built-in CH341 driver. A compiled out-of-tree driver (e.g. `ch34x.ko`) can be built and inserted; on the Jetson the driver was built in `/home/abaja/ch341-driver/` and loaded with `sudo insmod ch34x.ko`.
- `brltty` interference: `brltty` can claim generic USB-serial devices (often seen on headless systems). To disable it:

```bash
sudo systemctl stop brltty
sudo systemctl disable brltty
sudo pkill brltty || true
```

If the device node disappears, try rebinding the USB device (bus/device id will differ):

```bash
# find the device ID from lsusb (example)
lsusb
# assume bus id 1-2.3 (replace with your device)
echo -n "1-2.3" | sudo tee /sys/bus/usb/drivers/usb/unbind
sleep 1
echo -n "1-2.3" | sudo tee /sys/bus/usb/drivers/usb/bind
```

If you don't know the 1-2.3 identifier, inspect `/sys/bus/usb/devices/` after plugging/unplugging or examine `dmesg`.

Watchdog
- The `imu_watchdog.sh` script automates: stopping `brltty`, rebinding USB, and restarting the logger if `/dev/ttyUSB0` disappears. Run it in background during long data collection:

```bash
cd /home/abaja/imu_logger
nohup bash imu_watchdog.sh > watchdog.out 2>&1 &
```

Systemd service example (optional)
Create `/etc/systemd/system/imu-watchdog.service` with contents:

```
[Unit]
Description=HWT605 IMU watchdog + logger
After=network.target

[Service]
Type=simple
User=abaja
WorkingDirectory=/home/abaja/imu_logger
ExecStart=/bin/bash /home/abaja/imu_logger/imu_watchdog.sh
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now imu-watchdog.service
```

This helps ensure logger recovery across reboots.

Calibrate and UI notes
- The dashboard includes a `Calibrate Zero` button that captures the current roll/pitch/yaw and applies offsets to the displayed values (useful to zero the orientation).
- To clear calibration: currently restarting the UI or reloading the page will clear the captured offset; we can add a dedicated "Clear Calibration" control if you want.

Performance & polling
- The UI uses short polling to read `/api/latest`. For very high rates (100 Hz+), consider converting to a WebSocket push approach to reduce latency and rendering overhead.
- The IMU may not reach the requested 100 Hz depending on device firmware; measured effective rates around 50 Hz were observed after reconfiguration.

Troubleshooting checklist
- No `/dev/ttyUSB0`: check driver (`dmesg | tail`) and `lsusb`; build/load CH34x driver if missing.
- `Permission denied` when opening `/dev/ttyUSB0`: run logger as the device owner or add your user to the `dialout` group: `sudo usermod -aG dialout $USER` and re-login.
- Device vanishes intermittently: run `imu_watchdog.sh` and disable `brltty`.
- UI shows stale data: ensure `hwt605_logger.py` is running and producing new lines in `/home/abaja/imu_logger/logs/` (tail the active CSV).

Where to find files (on the Jetson)
- `hwt605_logger.py` — `/home/abaja/imu_logger/hwt605_logger.py`
- `hwt605_ui.py` — `/home/abaja/imu_logger/hwt605_ui.py`
- `imu_watchdog.sh` — `/home/abaja/imu_logger/imu_watchdog.sh`
- Logs directory — `/home/abaja/imu_logger/logs/` (files named `hwt605_YYYYMMDD.csv`)
- CH34x driver tree (if present) — `/home/abaja/ch341-driver/`

Developer notes
- To change default serial port or baud, edit `hwt605_logger.py` arguments or pass `--port` / `--baud` on the command line.
- The Flask UI exposes `/api/latest` which returns JSON with `sample` and `history` arrays; the front-end uses those to render Chart.js graphs and metric cards.

Next steps (suggestions)
- Add a dedicated `systemd` unit for the logger itself (not only watchdog) for robust boot persistence.
- Migrate the UI to WebSockets for lower latency and reduced CPU usage at very high sample rates.
- Add a "Clear Calibration" button to `hwt605_ui.py`.

If you want, I can:
- Add the `systemd` unit files and enable them.
- Implement a WebSocket-based UI push server.
- Add a small script to rotate/backup CSV logs to another host.


---
Saved README to the workspace. If you'd like, I can also commit these files or enable the `systemd` services next.