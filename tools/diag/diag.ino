// Slow-SPI diagnostic. The onboard LED shows the colour the screen should be:
// the Nano's RGB LED shows each colour, the DevKit's blue LED only blue.
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_GC9A01A.h>
#include <LcdBoard.h>

#define SPI_HZ  2000000  // library default is 24 MHz

Adafruit_GC9A01A tft(TFT_CS, TFT_DC, TFT_RST);

void led(bool r, bool g, bool b) {
#ifdef HAS_RGB_LED
  digitalWrite(LED_RED, !r);  // RGB LED is active low
  digitalWrite(LED_GREEN, !g);
  digitalWrite(LED_BLUE, !b);
#else
  digitalWrite(BLUE_LED, b && !r && !g);
#endif
}

void show(uint16_t colour, bool r, bool g, bool b) {
  led(r, g, b);
  tft.fillScreen(colour);
  delay(2000);
}

void setup() {
#ifdef HAS_RGB_LED
  pinMode(LED_RED, OUTPUT);
  pinMode(LED_GREEN, OUTPUT);
  pinMode(LED_BLUE, OUTPUT);
#else
  pinMode(BLUE_LED, OUTPUT);
#endif
  led(false, false, false);
  delay(500);  // let display power settle
}

void loop() {
  tft.begin(SPI_HZ);  // reset and re-init each cycle, so wires can be reseated live
  show(GC9A01A_RED, true, false, false);
  show(GC9A01A_GREEN, false, true, false);
  show(GC9A01A_BLUE, false, false, true);
  tft.fillScreen(GC9A01A_BLACK);
  tft.setTextColor(GC9A01A_WHITE);
  tft.setTextSize(3);
  tft.setCursor(66, 108);
  tft.print("Hello!");
  led(false, false, false);
  delay(3000);
}
