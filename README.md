# Arduino Nano ESP32 + GC9A01 round LCD

Display: ARCELI 1.28" round IPS TFT ([Amazon listing](https://www.amazon.it/dp/B0CFXW8TTH)).
Listing specs: GC9A01 driver, 240x240, SPI, 3-5 V supply, 38 x 45.5 x 3.2 mm module.

## Wiring

| Display     | Nano ESP32 |
|-------------|------------|
| VCC         | 3V3        |
| GND         | GND        |
| SCL (clock) | D13 (SCK)  |
| SDA (data)  | D11 (MOSI) |
| CS          | D10        |
| DC          | D9         |
| RST         | D8         |

Optional HW-504 joystick (ignore its "+5V" label; never connect it to VBUS):

| Joystick | Nano ESP32 |
|----------|------------|
| GND      | GND        |
| +5V      | D3 (set HIGH by the sketch, 3.3 V) |
| VRx      | A0         |
| VRy      | A1         |
| SW       | D2         |

Don't touch the stick while the board starts: its centre is calibrated then.

SCL/SDA are SPI signals here, not I2C. CS, DC and RST can move to other free pins.
Powered from 3V3, with 3.3 V logic from the Nano: no level shifter is needed.

## Tools

| Tool         | What it does                                   |
|--------------|------------------------------------------------|
| `hello`      | Minimal "Hello!" test                          |
| `diag`       | Slow-SPI colour cycle for checking wiring      |
| `joystick_test` | Shows stick position and button              |
| `pc_monitor` | CPU, GPU and RAM of this PC, sent over USB     |

    ./lcd list
    ./lcd build <tool>
    ./lcd upload <tool>
    ./lcd run <tool>      # PC-side program, if the tool has one
    ./lcd enable <tool>   # start its PC program at boot (undo: disable)
    ./lcd status <tool>   # service state and log

To add a tool, create `tools/<name>/<name>.ino`, plus `host.py` if it needs a PC program.

### pc_monitor controls

- Left/right: page (overview, CPU, GPU, RAM)
- Up/down: refresh the display faster/slower (every 1, 2 or 5 s)
- Press: switch between values and graph (last 120 samples, about 2 minutes)
- Long press: back to the overview

## Setup

To use the monitor on another computer, follow [INSTALL.md](INSTALL.md).

    arduino-cli lib install "Adafruit GC9A01A"
    sudo cp udev/60-arduino-nano-esp32.rules /etc/udev/rules.d/
    sudo udevadm control --reload-rules      # then replug the board

`pc_monitor` needs Python 3 with pyserial, and `nvidia-smi` for GPU stats.

## Troubleshooting

- Vertical noisy lines: CS and DC were swapped. Check CS = D10 and DC = D9.
- `LIBUSB_ERROR_ACCESS` on upload (Linux): the udev rule
  is missing or the board wasn't replugged after adding it. See Setup.
- `diag` cycles colours at a slow 2 MHz SPI clock, with the RGB LED matching
  the screen, to separate wiring problems from speed problems.
