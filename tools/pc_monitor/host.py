#!/usr/bin/env python3
"""Send PC stats to the pc_monitor sketch over USB serial."""

import argparse
import subprocess
import sys
import termios
import time
from collections.abc import Iterator
from pathlib import Path

import serial
from serial.tools import list_ports

BOARDS = {
    (0x2341, 0x0070): "Nano ESP32",
    (0x10C4, 0xEA60): "ESP32 DevKit",  # CP2102 USB-serial chip
}
CPU_SENSORS = {"coretemp", "k10temp"}  # Intel, AMD
RETRY_SECONDS = 3


def cpu_times() -> tuple[int, int]:
    """Read cumulative CPU time.

    Returns:
        The (idle, total) jiffies since boot.
    """
    with Path("/proc/stat").open(encoding="ascii") as stat:
        # user nice system idle iowait irq softirq steal (guest is inside user)
        values = [int(v) for v in stat.readline().split()[1:9]]
    return values[3] + values[4], sum(values)


def cpu_temp() -> int:
    """Read the CPU package temperature.

    Returns:
        Degrees Celsius, or -1 if unavailable.
    """
    for hwmon in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            if (hwmon / "name").read_text().strip() not in CPU_SENSORS:
                continue
            for label in hwmon.glob("temp*_label"):
                if label.read_text().startswith(("Package", "Tctl")):
                    source = label.with_name(label.name.replace("label", "input"))
                    return round(int(source.read_text()) / 1000)
        except (OSError, ValueError):
            continue
    return -1


def ram_mb() -> tuple[int, int]:
    """Read memory usage.

    Returns:
        The (used, total) RAM in MB.
    """
    info = {}
    with Path("/proc/meminfo").open(encoding="ascii") as meminfo:
        for row in meminfo:
            key, value = row.split(":")
            info[key] = int(value.split()[0])
    total = info["MemTotal"]
    return (total - info["MemAvailable"]) // 1024, total // 1024


def gpu_stats() -> tuple[int, int]:
    """Read the first NVIDIA GPU.

    Returns:
        The (utilisation %, temperature C), or (-1, -1) if unavailable.
    """
    command = [
        "nvidia-smi",
        "--query-gpu=utilization.gpu,temperature.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        output = subprocess.run(
            command, capture_output=True, text=True, timeout=3, check=True
        ).stdout
        load, temp = output.splitlines()[0].split(",")
        return int(load), int(temp)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return -1, -1


def find_port() -> str | None:
    """Find a supported board's serial port.

    Returns:
        The device path of the first one found, or None if none is connected.
    """
    for port in list_ports.comports():
        if (port.vid, port.pid) in BOARDS:
            return port.device
    return None


def connect(port: str | None) -> serial.Serial:
    """Open the board's serial port.

    Args:
        port: Device path, or None to auto-detect.

    Returns:
        The open port.

    Raises:
        serial.SerialException: If the board is missing or can't be opened.
    """
    device = port or find_port()
    if device is None:
        raise serial.SerialException("No supported board connected")
    link = serial.Serial(timeout=1, write_timeout=2, exclusive=True)
    link.port = device
    link.baudrate = 115200
    if is_devkit(device):
        # Its DTR/RTS lines drive the reset and boot pins: keep both released,
        # or opening the port restarts the board.
        link.dtr = False
        link.rts = False
    link.open()
    return link


def is_devkit(device: str) -> bool:
    """Tell whether a serial port belongs to the ESP32 DevKit.

    Args:
        device: Device path.

    Returns:
        True if its USB ID is the DevKit's.
    """
    return any(
        port.device == device and BOARDS.get((port.vid, port.pid)) == "ESP32 DevKit"
        for port in list_ports.comports()
    )


def samples(interval: float) -> Iterator[str]:
    """Yield one protocol line per interval.

    Args:
        interval: Seconds between samples.

    Yields:
        A newline-terminated stats line.
    """
    idle, total = cpu_times()
    while True:
        time.sleep(interval)
        new_idle, new_total = cpu_times()
        elapsed = new_total - total
        busy = elapsed - (new_idle - idle)
        load = max(0, min(100, round(100 * busy / elapsed))) if elapsed else 0
        idle, total = new_idle, new_total
        values = (load, cpu_temp(), *gpu_stats(), *ram_mb())
        yield f"S,{','.join(map(str, values))}\n"


def serve(port: str | None, interval: float) -> None:
    """Send stats forever, waiting quietly whenever the board is absent.

    Args:
        port: Device path, or None to auto-detect.
        interval: Seconds between samples.
    """
    last_error = ""
    while True:
        try:
            with connect(port) as link:
                print(f"Connected to {link.port}", flush=True)
                last_error = ""
                for message in samples(interval):
                    link.write(message.encode("ascii"))
        except (OSError, termios.error) as error:  # includes SerialException
            if str(error) != last_error:  # log each problem once
                last_error = str(error)
                print(f"{error}; waiting", file=sys.stderr, flush=True)
        time.sleep(RETRY_SECONDS)


def main() -> None:
    """Parse arguments and run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="serial port (default: auto-detect)")
    parser.add_argument("--interval", type=float, default=1.0, help="seconds")
    parser.add_argument("--dry-run", action="store_true", help="print, don't send")
    args = parser.parse_args()
    if args.dry_run:
        for message in samples(args.interval):
            print(message, end="", flush=True)
    serve(args.port, args.interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
