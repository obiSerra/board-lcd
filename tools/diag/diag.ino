// Slow-SPI diagnostic. The onboard RGB LED shows the colour the screen should be.
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_GC9A01A.h>

#define TFT_CS  D10
#define TFT_DC  D9
#define TFT_RST D8
#define SPI_HZ  2000000  // library default is 24 MHz

Adafruit_GC9A01A tft(TFT_CS, TFT_DC, TFT_RST);

void show(uint16_t colour, bool r, bool g, bool b) {
  digitalWrite(LED_RED, !r);  // RGB LED is active low
  digitalWrite(LED_GREEN, !g);
  digitalWrite(LED_BLUE, !b);
  tft.fillScreen(colour);
  delay(2000);
}

void setup() {
  pinMode(LED_RED, OUTPUT);
  pinMode(LED_GREEN, OUTPUT);
  pinMode(LED_BLUE, OUTPUT);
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
  digitalWrite(LED_RED, HIGH);
  digitalWrite(LED_GREEN, HIGH);
  digitalWrite(LED_BLUE, HIGH);
  delay(3000);
}
