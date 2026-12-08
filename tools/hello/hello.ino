#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_GC9A01A.h>

#define TFT_CS  D10
#define TFT_DC  D9
#define TFT_RST D8

// Hardware SPI: SCK = D13, MOSI = D11
Adafruit_GC9A01A tft(TFT_CS, TFT_DC, TFT_RST);

void setup() {
  tft.begin();
  tft.fillScreen(GC9A01A_BLACK);
  tft.setTextColor(GC9A01A_WHITE);
  tft.setTextSize(3);
  tft.setCursor(66, 108);  // "Hello!" is 108x24 px at size 3; screen is 240x240
  tft.print("Hello!");
}

void loop() {}
