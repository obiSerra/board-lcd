# Install the PC monitor on another Linux computer

The sketch is stored on the board, so the other computer only needs the PC program.
These steps need a Linux distribution with systemd and Python 3.10 or newer.
Windows and macOS are not supported.

1. Copy this whole folder to the other computer, somewhere permanent such as
   `~/Projects/arduino-lcd`. Open a terminal in it.

2. Install pyserial:

       sudo apt install python3-serial      # Debian, Ubuntu
       sudo dnf install python3-pyserial    # Fedora
       sudo pacman -S python-pyserial       # Arch

3. Allow access to the board (once per computer):

       sudo cp udev/60-arduino-lcd.rules /etc/udev/rules.d/
       sudo udevadm control --reload-rules

4. Connect the board with a USB data cable. If it was already connected, replug it.

5. Test it. The rings should appear; then press Ctrl+C:

       ./lcd run pc_monitor

6. Start it automatically at boot (asks for your sudo password):

       ./lcd enable pc_monitor

The service runs as your user, not root, and starts before anyone logs in.
It waits quietly while the board is not connected, and resumes within a
few seconds of plugging it in. Repeat these steps on each computer, then move the
board between them freely.

## Good to know

- Choose the screen layout at <http://localhost:8080> while the PC program runs.
- GPU figures need an NVIDIA card with `nvidia-smi`; otherwise they show `--`.
- CPU temperature supports Intel (`coretemp`) and AMD (`k10temp`); otherwise `--`.
- If you move the folder, run `./lcd enable pc_monitor` again from the new place.
- Status and log: `./lcd status pc_monitor`
- Remove: `./lcd disable pc_monitor`
- While enabled, it sends stats to whichever sketch is on the board. Before using a
  different tool that reads USB serial, run `./lcd disable pc_monitor`.

## If it doesn't work

| Message | Fix |
|---|---|
| `No supported board connected` | Check the cable (it must carry data) and `lsusb`: look for `2341:0070` (Nano ESP32) or `10c4:ea60` (DevKit) |
| `Permission denied` | Repeat step 3, then replug the board |
| `Could not exclusively lock port` | The monitor is already running; check `./lcd status pc_monitor` |
| `pyserial is missing` | Repeat step 2 |
| Screen says "waiting for data..." | Run `./lcd status pc_monitor` and read the log |

## Only if the board needs the sketch again

Install `arduino-cli`, then:

    arduino-cli core install arduino:esp32        # Nano ESP32
    arduino-cli config add board_manager.additional_urls \
        https://espressif.github.io/arduino-esp32/package_esp32_index.json
    arduino-cli core update-index
    arduino-cli core install esp32:esp32          # ESP32 DevKit
    arduino-cli lib install "Adafruit GC9A01A"
    ./lcd upload pc_monitor
