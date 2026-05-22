# Jetson HWT605 IMU Logging Guide

## 1) SSH into Jetson
From your Windows terminal:

```powershell
ssh abaja@192.168.137.206
```

## 2) Verify IMU USB device is visible
On Jetson:

```bash
lsusb | grep -i "1a86\|QinHeng\|CH340"
```

Expected device family:
- CH340 / CH341 USB-serial converter

## 3) Run the logger program
The logger created on Jetson is at:
- `~/imu_logger/hwt605_logger.py`

Run it with:

```bash
python3 ~/imu_logger/hwt605_logger.py
```

If your IMU is on a specific serial port, pass it explicitly:

```bash
python3 ~/imu_logger/hwt605_logger.py --port /dev/ttyUSB0
```

## 4) Where logs are saved
CSV logs are written to:
- `~/imu_logger/logs/hwt605_YYYYMMDD.csv`

Each row contains:
- timestamp_utc
- roll_deg, pitch_deg, yaw_deg
- ax_g, ay_g, az_g
- gx_dps, gy_dps, gz_dps
- temperature_c

## 5) Live monitor while logging
In another SSH terminal:

```bash
tail -f ~/imu_logger/logs/hwt605_$(date +%Y%m%d).csv
```

## 6) If /dev/ttyUSB0 disappears
Some Jetson images run `brltty`, which can steal CH340 devices.

Check:

```bash
ps -ef | grep brltty | grep -v grep
```

If needed (one-time workaround):

```bash
pkill -9 brltty
```

Then restart logger.

## 7) Optional: start logger in background

```bash
nohup python3 ~/imu_logger/hwt605_logger.py --port /dev/ttyUSB0 > ~/imu_logger/logger.out 2>&1 &
```

Stop it:

```bash
pkill -f hwt605_logger.py
```
