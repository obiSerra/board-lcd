# ESP32 + GC9A01 round LCD

Display: ARCELI 1.28" round IPS TFT ([Amazon listing](https://www.amazon.it/dp/B0CFXW8TTH)).
Listing specs: GC9A01 driver, 240x240, SPI, 3-5 V supply, 38 x 45.5 x 3.2 mm module.

## Boards

| Board | `./lcd` name | Arduino board ID |
|-------|--------------|------------------|
| Arduino Nano ESP32 | `nano` | `arduino:esp32:nano_nora` |
| ESP32-WROOM-32 DevKit, 30 pins, CP2102 USB chip (e.g. ELEGOO) | `devkit` | `esp32:esp32:esp32` |

Pins for each board are in [LcdBoard.h](libraries/LcdBoard/src/LcdBoard.h).

## Wiring

Power the display from **3V3**, never from VIN or VBUS (5 V). Both boards use 3.3 V
logic, so no level shifter is needed. SCL/SDA are SPI signals here, not I2C.

| Display     | Nano ESP32 | DevKit |
|-------------|------------|--------|
| VCC         | 3V3        | 3V3    |
| GND         | GND        | GND    |
| SCL (clock) | D13        | D18    |
| SDA (data)  | D11        | D23    |
| CS          | D10        | D5     |
| DC          | D9         | D21    |
| RST         | D8         | D22    |

Optional HW-504 joystick, Nano ESP32 only (ignore its "+5V" label; the sketch
powers it from D3 at 3.3 V):

| Joystick | Nano ESP32 |
|----------|------------|
| GND      | GND        |
| +5V      | D3         |
| VRx      | A0         |
| VRy      | A1         |
| SW       | D2         |

Don't touch the stick while the board starts: its centre is calibrated then.

On the DevKit, leave D0, D2, D12 and D15 free (they set how the board starts),
and RX0/TX0 (USB serial).

## Tools

| Tool         | What it does                                   |
|--------------|------------------------------------------------|
| `hello`      | Minimal "Hello!" test                          |
| `diag`       | Slow-SPI colour cycle for checking wiring      |
| `joystick_test` | Shows stick position and button (Nano only)  |
| `pc_monitor` | CPU, GPU and RAM of this PC, sent over USB     |

    ./lcd list
    ./lcd build <tool> [nano|devkit]    # no board connected or named: builds for both
    ./lcd upload <tool> [nano|devkit]   # board defaults to the connected one
    ./lcd run <tool>      # PC-side program, if the tool has one
    ./lcd enable <tool> [args]   # start its PC program at boot (undo: disable)
    ./lcd status <tool>   # service state and log

To add a tool, create `tools/<name>/<name>.ino`, plus `host.py` if it needs a PC program.
Include `<LcdBoard.h>` for the pins. For an off-screen frame, use `BandCanvas` from
[BandCanvas.h](libraries/LcdBoard/src/BandCanvas.h): the DevKit has no PSRAM, so it
draws the frame in two bands, calling your drawing function once per band.

### pc_monitor layout

While the PC program runs (`./lcd run pc_monitor`, or enabled at boot), open
<http://localhost:8080> to choose the page, values or graph, and how often the
screen refreshes. The page previews the screen with live stats. To use another port,
pass `--web-port`; to reach the page from other devices on your network, pass
`--web-host 0.0.0.0` (anyone on the network can then change the layout), e.g.
`./lcd enable pc_monitor --web-host 0.0.0.0`, and allow the port through the firewall:
`sudo ufw allow from 192.168.0.0/16 to any port 8080 proto tcp`.
The overview page shows the page's address at the bottom (with `0.0.0.0`, this PC's
address on the local network).

The page also has a sleep page (sleeping cat eyes), which the screen shows by itself
while no stats arrive. With auto-sleep on, the screen also sleeps once CPU, GPU and
RAM usage all stay below the chosen percentage for a minute, and wakes as soon as
any goes over it. Metrics that are unavailable are ignored.

The alarm makes the background blink red (every half second) once CPU, GPU or RAM
usage stays over the chosen percentage (90% by default) for 5 seconds, or the CPU
or GPU temperature reaches 85 C. It stops as soon as everything is back under. During
an alarm the values refresh with each blink, and the sleep page gives way to the
overview. Choose Off on the page to turn it off.

To change the page's browser-tab title, or to add a name to its heading
("PC Monitor layout - Desktop"), copy `tools/pc_monitor/.env.sample` to
`tools/pc_monitor/.env`, edit it, and restart the PC program
(`sudo systemctl restart lcd-pc_monitor` if enabled). `.env` is not committed, so
each computer can have its own.

Your choices are saved in `~/.local/state/arduino-lcd/pc_monitor.json` and come back
when the PC program restarts. Delete that file to go back to the defaults.

On the Nano ESP32, the joystick changes the layout too (the web page doesn't see
those changes):

- Left/right: page (overview, CPU, GPU, RAM)
- Up/down: refresh the display faster/slower (every 1, 2 or 5 s)
- Press: switch between values and graph (last 120 samples, about 2 minutes)
- Long press: back to the overview

## Setup

To use the monitor on another computer, follow [INSTALL.md](INSTALL.md).

    arduino-cli core install arduino:esp32        # Nano ESP32
    arduino-cli config add board_manager.additional_urls \
        https://espressif.github.io/arduino-esp32/package_esp32_index.json
    arduino-cli core update-index
    arduino-cli core install esp32:esp32          # DevKit
    arduino-cli lib install "Adafruit GC9A01A"
    sudo cp udev/60-arduino-lcd.rules /etc/udev/rules.d/
    sudo udevadm control --reload-rules      # then replug the board

`pc_monitor` needs Python 3 with pyserial, and `nvidia-smi` for GPU stats.
Building also needs pyserial in the `python` that `arduino-cli` finds first in
`PATH`: the ESP32 upload tool is a Python script.

The sketches use the local [LcdBoard](libraries/LcdBoard) library; `./lcd` passes it to
`arduino-cli`. To build in the Arduino IDE instead, copy that folder into your
Arduino `libraries` folder.

## Troubleshooting

- Vertical noisy lines: CS and DC were swapped. Check them against the wiring table.
- `LIBUSB_ERROR_ACCESS` on upload (Linux): the udev rule
  is missing or the board wasn't replugged after adding it. See Setup.
- DevKit upload stuck at "Connecting...": hold BOOT until writing starts.
  Stop `pc_monitor` first if it is enabled (`./lcd disable pc_monitor`): it holds the port.
- `ModuleNotFoundError: No module named 'serial'` while building: install pyserial
  for the `python` in your `PATH` (see Setup).
- `diag` cycles colours at a slow 2 MHz SPI clock, to separate wiring problems
  from speed problems. The Nano's RGB LED shows the colour the screen should be;
  the DevKit's blue LED lights during the blue step.
