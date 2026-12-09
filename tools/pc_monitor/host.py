#!/usr/bin/env python3
"""Send PC stats to the pc_monitor sketch over USB serial.

Also serves a web page on this PC for choosing the screen's layout.
"""

import argparse
import html
import json
import os
import socket
import struct
import subprocess
import sys
import termios
import threading
import time
from collections.abc import Iterator
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import serial
from serial.tools import list_ports

BOARDS = {
    (0x2341, 0x0070): "Nano ESP32",
    (0x10C4, 0xEA60): "ESP32 DevKit",  # CP2102 USB-serial chip
}
CPU_SENSORS = {"coretemp", "k10temp"}  # Intel, AMD
RETRY_SECONDS = 3
# Resend the web page's address and the alarm this often: the board drops lines that
# arrive while it restarts, e.g. right after an upload, and the port stays open meanwhile.
RESEND_SECONDS = 10
PAGE_FILE = Path(__file__).with_name("index.html")
# Page title and name; see .env.sample. Variables set in the environment win.
ENV_FILE = Path(__file__).with_name(".env")
PAGE_HEADING = "PC Monitor layout"
# Where the layout is saved; ./lcd sets LCD_STATE_DIR for both run and the boot service.
STATE_DIR = Path(
    os.environ.get("LCD_STATE_DIR", Path.home() / ".local/state/arduino-lcd")
)

# Layout choices, in the order the sketch numbers them.
PAGES = ("overview", "cpu", "gpu", "ram", "sleep")
VIEWS = ("values", "graph")
REFRESH_SECONDS = (1, 2, 5)
# Auto-sleep: show the sleep page once CPU, GPU and RAM all stay below this
# percentage for QUIET_SECONDS; 0 turns it off.
AUTO_SLEEP_PERCENT = (0, 5, 10, 20, 30)
QUIET_SECONDS = 60
# Alarm: the screen blinks red once CPU, GPU or RAM usage stays over this percentage,
# or a temperature at or above HOT_C, for ALARM_SECONDS; 0 turns it off.
ALARM_PERCENT = (0, 80, 90, 95)
HOT_C = 85  # the sketch shows temperatures from here in red
ALARM_SECONDS = 5
# --web-host values that listen on every interface.
ALL_INTERFACES = {"", "0.0.0.0", "::"}
CHOICES = {
    "page": PAGES,
    "view": VIEWS,
    "refresh": REFRESH_SECONDS,
    "auto_sleep": AUTO_SLEEP_PERCENT,
    "alarm": ALARM_PERCENT,
}


class State:
    """Layout and latest stats, shared between the serial loop and the web server."""

    def __init__(self, settings_file: Path | None = None) -> None:
        """Start with the saved layout, or the sketch's own defaults.

        Args:
            settings_file: JSON file to load the layout from and save it to,
                or None to neither load nor save.
        """
        self.settings_file = settings_file
        self.lock = threading.Lock()
        self.changed = threading.Event()  # wakes the serial loop
        self.layout = {
            "page": "overview",
            "view": "values",
            "refresh": 1,
            "auto_sleep": 0,
            "alarm": 90,
        }
        self.version = 0
        self.port: str | None = None
        self.stats: dict[str, int] = {}
        # When all metrics went below the auto-sleep threshold.
        self.quiet_since: float | None = None
        self.auto_asleep = False
        # When something went over the alarm threshold.
        self.over_since: float | None = None
        self.alarm = False
        # Where the web page listens, once it has started.
        self.web: tuple[str, int] | None = None
        self.load()

    def load(self) -> None:
        """Load the saved layout, keeping defaults for anything missing or invalid."""
        if self.settings_file is None:
            return
        try:
            saved = json.loads(self.settings_file.read_text())
            items = saved.items()
        except FileNotFoundError:
            return
        except (OSError, ValueError, AttributeError) as error:
            log(f"Ignoring saved settings in {self.settings_file}: {error}")
            return
        for key, value in items:
            try:
                validate(key, value)
            except ValueError as error:
                log(f"Ignoring saved setting: {error}")
            else:
                self.layout[key] = value

    def save(self) -> None:
        """Write the layout to the settings file; call with the lock held."""
        if self.settings_file is None:
            return
        temporary = self.settings_file.with_suffix(".tmp")
        try:
            self.settings_file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(self.layout, indent=2) + "\n")
            temporary.replace(self.settings_file)  # atomic: never a half-written file
        except OSError as error:
            log(f"Couldn't save settings to {self.settings_file}: {error}")

    def update_layout(self, changes: dict[str, object]) -> None:
        """Apply a layout change from the web page.

        Args:
            changes: Some of the CHOICES keys, with allowed values.

        Raises:
            ValueError: If a key or value is not allowed.
        """
        for key, value in changes.items():
            validate(key, value)
        with self.lock:
            self.layout.update(changes)
            self.save()
            if "auto_sleep" in changes:  # a new threshold restarts the quiet minute
                self.quiet_since = None
                self.auto_asleep = False
            if "alarm" in changes:  # likewise the 5 s over the alarm threshold
                self.over_since = None
                self.alarm = False
            self.version += 1
        self.changed.set()

    def note_stats(self, stats: dict[str, int]) -> None:
        """Store a sample and update auto-sleep and the alarm.

        Args:
            stats: As returned by Sampler.read.
        """
        now = time.monotonic()
        with self.lock:
            self.stats = stats
            threshold = self.layout["auto_sleep"]
            values = [value for value in percentages(stats) if value >= 0]
            quiet = (
                threshold > 0 and bool(values) and all(v < threshold for v in values)
            )
            if not quiet:
                self.quiet_since = None
            elif self.quiet_since is None:
                self.quiet_since = now
            asleep = quiet and now - self.quiet_since >= QUIET_SECONDS
            if asleep != self.auto_asleep:
                self.auto_asleep = asleep
                self.version += 1  # the stream loop then sends the new page
            limit = self.layout["alarm"]
            over = limit > 0 and (
                any(value > limit for value in percentages(stats))
                or max(stats["cpu_temp"], stats["gpu_temp"]) >= HOT_C
            )
            if not over:
                self.over_since = None
            elif self.over_since is None:
                self.over_since = now
            self.alarm = over and now - self.over_since >= ALARM_SECONDS

    def disconnected(self) -> None:
        """Forget the board's stats and auto-sleep after it goes away."""
        with self.lock:
            self.port = None
            self.stats = {}
            self.quiet_since = None
            self.auto_asleep = False
            self.over_since = None
            self.alarm = False

    def control_line(self) -> tuple[int, str]:
        """Encode the layout for the sketch.

        Returns:
            The layout version and its newline-terminated "C" line.
        """
        with self.lock:
            page = "sleep" if self.auto_asleep else self.layout["page"]
            numbers = (
                PAGES.index(page),
                VIEWS.index(self.layout["view"]),
                REFRESH_SECONDS.index(self.layout["refresh"]),
            )
            return self.version, f"C,{','.join(map(str, numbers))}\n"

    def web_address(self) -> str:
        """Describe where other devices can open the web page.

        Returns:
            "<address>:<port>", or "" if the page isn't running or this PC has
            no network address.
        """
        with self.lock:
            web = self.web
        if web is None:
            return ""
        host, port = web
        if host in ALL_INTERFACES:
            host = lan_address()
            if host is None:
                return ""
        return f"{host}:{port}"

    def snapshot(self) -> dict[str, object]:
        """Describe everything the web page shows.

        Returns:
            A JSON-ready dict.
        """
        with self.lock:
            return {
                "layout": dict(self.layout),
                "choices": CHOICES,
                "connected": self.port,
                "stats": dict(self.stats),
                "auto_asleep": self.auto_asleep,
                "quiet_seconds": QUIET_SECONDS,
                "alarm": self.alarm,
                "alarm_seconds": ALARM_SECONDS,
                "hot_c": HOT_C,
            }


def validate(key: str, value: object) -> None:
    """Check one layout setting.

    Args:
        key: One of the CHOICES keys.
        value: Its new value.

    Raises:
        ValueError: If the key is unknown or the value not one of its choices.
    """
    allowed = CHOICES.get(key, ())
    if value not in allowed or type(value) is not type(allowed[0]):  # no True for 1
        raise ValueError(f"{key}={value!r} is not allowed")


def log(message: str) -> None:
    """Print a problem to stderr, which the boot service's log keeps.

    Args:
        message: What went wrong.
    """
    print(message, file=sys.stderr, flush=True)


def percentages(stats: dict[str, int]) -> tuple[int, int, int]:
    """Express a sample as usage percentages.

    Args:
        stats: As returned by Sampler.read.

    Returns:
        CPU, GPU and RAM usage in percent, -1 for any that is unavailable.
    """
    total = stats["ram_total"]
    ram = (
        100 * stats["ram_used"] // total if total > 0 and stats["ram_used"] >= 0 else -1
    )
    return stats["cpu"], stats["gpu"], ram


def lan_address() -> str | None:
    """Find this PC's address on the local network.

    Takes the default route with the lowest metric from the main routing table,
    so a wired link wins over Wi-Fi, and a VPN that sends internet traffic through
    its own interface doesn't hide the local address.

    Returns:
        The IPv4 address, or None if there is no default route.
    """
    routes = []
    try:
        with Path("/proc/net/route").open(encoding="ascii") as table:
            next(table)  # header
            for row in table:
                fields = row.split()
                # Destination 0 = default; flags 3 = up, via a gateway.
                if fields[1] == "00000000" and int(fields[3], 16) & 3 == 3:
                    routes.append((int(fields[6]), int(fields[2], 16)))
    except (OSError, ValueError, IndexError, StopIteration):
        return None
    if not routes:
        return None
    gateway = socket.inet_ntoa(struct.pack("=I", min(routes)[1]))  # native byte order
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect((gateway, 9))  # sends nothing: only picks the source address
            return probe.getsockname()[0]
        except OSError:
            return None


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


class Sampler:
    """Measures CPU load between calls, plus the other stats."""

    def __init__(self) -> None:
        """Start measuring CPU load from now."""
        self.idle, self.total = cpu_times()

    def read(self) -> dict[str, int]:
        """Take a sample.

        Returns:
            The stats, with -1 for any that are unavailable.
        """
        idle, total = cpu_times()
        elapsed = total - self.total
        busy = elapsed - (idle - self.idle)
        load = max(0, min(100, round(100 * busy / elapsed))) if elapsed else 0
        self.idle, self.total = idle, total
        gpu, gpu_temp = gpu_stats()
        ram_used, ram_total = ram_mb()
        return {
            "cpu": load,
            "cpu_temp": cpu_temp(),
            "gpu": gpu,
            "gpu_temp": gpu_temp,
            "ram_used": ram_used,
            "ram_total": ram_total,
        }


def stats_line(stats: dict[str, int]) -> str:
    """Encode stats for the sketch.

    Args:
        stats: As returned by Sampler.read.

    Returns:
        The newline-terminated "S" line.
    """
    return f"S,{','.join(map(str, stats.values()))}\n"


def samples(interval: float) -> Iterator[str]:
    """Yield one stats line per interval.

    Args:
        interval: Seconds between samples.

    Yields:
        A newline-terminated stats line.
    """
    sampler = Sampler()
    while True:
        time.sleep(interval)
        yield stats_line(sampler.read())


def stream(link: serial.Serial, interval: float, state: State) -> None:
    """Send the layout whenever it changes, and stats once per interval.

    Args:
        link: The open port.
        interval: Seconds between samples.
        state: Shared layout and stats.
    """
    sampler = Sampler()
    sent_version = -1  # always send the layout first: the board may have restarted
    sent = {}  # the web page's address and the alarm, by line type
    sent_at = 0.0
    next_sample = time.monotonic() + interval
    while True:
        version, control = state.control_line()
        if version != sent_version:
            link.write(control.encode("ascii"))
            sent_version = version
        with state.lock:
            alarm = state.alarm
        lines = {
            "W": state.web_address(),  # may change, e.g. on a new DHCP lease
            "A": str(int(alarm)),
        }
        now = time.monotonic()
        resend = now - sent_at >= RESEND_SECONDS
        if resend:
            sent_at = now
        for kind, value in lines.items():
            if resend or sent.get(kind) != value:
                link.write(f"{kind},{value}\n".encode("ascii", errors="replace"))
                sent[kind] = value
        remaining = next_sample - time.monotonic()
        if remaining > 0:
            state.changed.wait(remaining)
            state.changed.clear()
            continue
        stats = sampler.read()
        link.write(stats_line(stats).encode("ascii"))
        state.note_stats(stats)
        next_sample = max(next_sample + interval, time.monotonic())


def serve(port: str | None, interval: float, state: State) -> None:
    """Send stats forever, waiting quietly whenever the board is absent.

    Args:
        port: Device path, or None to auto-detect.
        interval: Seconds between samples.
        state: Shared layout and stats.
    """
    last_error = ""
    while True:
        try:
            with connect(port) as link:
                print(f"Connected to {link.port}", flush=True)
                last_error = ""
                with state.lock:
                    state.port = link.port
                stream(link, interval, state)
        except (OSError, termios.error) as error:  # includes SerialException
            if str(error) != last_error:  # log each problem once
                last_error = str(error)
                print(f"{error}; waiting", file=sys.stderr, flush=True)
        state.disconnected()
        time.sleep(RETRY_SECONDS)


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines, skipping blank lines and # comments.

    Args:
        path: The file; a missing file gives no values.

    Returns:
        The values, with matching surrounding quotes removed.
    """
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        return {}
    values = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values


def page_texts() -> dict[str, str]:
    """Work out the page's title and heading from .env and the environment.

    Returns:
        HTML-escaped text for the page's {{title}} and {{heading}} placeholders.
    """
    settings = {**read_env_file(ENV_FILE), **os.environ}
    title = settings.get("PAGE_TITLE", "").strip() or PAGE_HEADING
    name = settings.get("PAGE_NAME", "").strip()
    heading = f"{PAGE_HEADING} - {name}" if name else PAGE_HEADING
    return {"title": html.escape(title), "heading": html.escape(heading)}


def make_handler(state: State) -> type[BaseHTTPRequestHandler]:
    """Build the web page's request handler.

    Args:
        state: Shared layout and stats.

    Returns:
        A handler class for ThreadingHTTPServer.
    """
    texts = page_texts()

    def page() -> bytes:
        """Return the page with its title and heading filled in."""
        content = PAGE_FILE.read_text()
        for key, value in texts.items():
            content = content.replace("{{" + key + "}}", value)
        return content.encode()

    class Handler(BaseHTTPRequestHandler):
        """Serves the page, GET /api/state and POST /api/layout."""

        def do_GET(self) -> None:
            """Send the page or the current state."""
            if self.path == "/":
                self.reply(HTTPStatus.OK, page(), "text/html")
            elif self.path == "/api/state":
                self.reply_json(HTTPStatus.OK, state.snapshot())
            else:
                self.reply_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        def do_POST(self) -> None:
            """Change the layout.

            Only JSON bodies are accepted, so other websites can't post here
            without a CORS preflight, which this server never approves.
            """
            if self.path != "/api/layout":
                self.reply_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            if self.headers.get_content_type() != "application/json":
                self.reply_json(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "send JSON"}
                )
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                changes = json.loads(self.rfile.read(min(length, 4096)))
                if not isinstance(changes, dict):
                    raise TypeError("expected a JSON object")
                state.update_layout(changes)
            except (ValueError, TypeError) as error:  # includes JSONDecodeError
                self.reply_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            self.reply_json(HTTPStatus.OK, state.snapshot())

        def reply_json(self, status: HTTPStatus, body: dict[str, object]) -> None:
            """Send a JSON response.

            Args:
                status: HTTP status.
                body: JSON-ready dict.
            """
            self.reply(status, json.dumps(body).encode(), "application/json")

        def reply(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
            """Send a response.

            Args:
                status: HTTP status.
                body: Response bytes.
                content_type: MIME type.
            """
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            """Keep the page's polling out of the log."""

    return Handler


def start_web(host: str, port: int, state: State) -> None:
    """Serve the layout page in a background thread.

    If the port is taken, log it and carry on without the page. Once it runs,
    state.web says where.

    Args:
        host: Address to listen on.
        port: TCP port.
        state: Shared layout and stats.
    """
    try:
        server = ThreadingHTTPServer((host, port), make_handler(state))
    except OSError as error:
        print(
            f"Web page unavailable on {host}:{port}: {error}",
            file=sys.stderr,
            flush=True,
        )
        return
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with state.lock:
        state.web = (host, port)
    print(f"Layout page: http://{host}:{port}/", flush=True)


def main() -> None:
    """Parse arguments and run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="serial port (default: auto-detect)")
    parser.add_argument("--interval", type=float, default=1.0, help="seconds")
    parser.add_argument("--dry-run", action="store_true", help="print, don't send")
    parser.add_argument(
        "--web-host",
        default="127.0.0.1",
        help="address for the layout page (default: this PC only; 0.0.0.0 for the network)",
    )
    parser.add_argument(
        "--web-port", type=int, default=8080, help="port for the layout page"
    )
    parser.add_argument(
        "--settings",
        type=Path,
        default=STATE_DIR / "pc_monitor.json",
        help="file the layout is saved in (default: %(default)s)",
    )
    args = parser.parse_args()
    if args.dry_run:
        for message in samples(args.interval):
            print(message, end="", flush=True)
    state = State(args.settings)
    start_web(args.web_host, args.web_port, state)
    serve(args.port, args.interval, state)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
