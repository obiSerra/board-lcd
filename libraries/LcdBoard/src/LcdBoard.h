// Pin map for each supported board. The display uses the board's hardware SPI pins.
#pragma once
#include <Arduino.h>

#if defined(ARDUINO_NANO_ESP32)
// Arduino Nano ESP32 (arduino:esp32:nano_nora). SPI: SCK = D13, MOSI = D11.
#define BOARD_NAME "Nano ESP32"
#define TFT_CS    D10
#define TFT_DC    D9
#define TFT_RST   D8
#define HAS_JOYSTICK 1  // optional HW-504
#define JOY_POWER D3  // powers the joystick (about 0.7 mA); never use for the display
#define JOY_X     A0
#define JOY_Y     A1
#define JOY_SW    D2
#define HAS_RGB_LED 1  // LED_RED, LED_GREEN, LED_BLUE, active low

#elif defined(ARDUINO_ESP32_DEV)
// ESP32-WROOM-32 DevKit, 30 pins (esp32:esp32:esp32). SPI: SCK = D18, MOSI = D23.
#define BOARD_NAME "ESP32 DevKit"
#define TFT_CS    5
#define TFT_DC    21
#define TFT_RST   22
#define BLUE_LED  2   // active high

#else
#error "Unsupported board: build with ./lcd, which picks a supported one"
#endif
