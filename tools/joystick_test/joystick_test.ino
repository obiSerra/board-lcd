// HW-504 joystick test: shows stick position and button on the screen.
// Leave the stick alone during startup: its centre is calibrated then.
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_GC9A01A.h>

#define TFT_CS  D10
#define TFT_DC  D9
#define TFT_RST D8

#define JOY_POWER D3  // powers the joystick (about 0.7 mA); never use for the display
#define JOY_X     A0
#define JOY_Y     A1
#define JOY_SW    D2

const uint16_t BLACK = 0x0000, WHITE = 0xFFFF, GREY = 0x8410, GREEN = 0x07E0, ORANGE = 0xFD20;
const int DEAD_ZONE = 250;  // raw ADC counts of 4095

Adafruit_GC9A01A tft(TFT_CS, TFT_DC, TFT_RST);
GFXcanvas16 canvas(240, 240);
int centreX, centreY;
unsigned long lastPrint = 0, lastLoop = 0, maxGap = 0;
int minX = 4095, maxX = 0, minY = 4095, maxY = 0, presses = 0;  // since boot
bool wasPressed = false;

int average(int pin, int count) {
  long sum = 0;
  for (int i = 0; i < count; i++) sum += analogRead(pin);
  return sum / count;
}

// Scale to -100..100, with each side using its own range.
int scaled(int raw, int centre) {
  int offset = raw - centre;
  if (abs(offset) < DEAD_ZONE) return 0;
  int range = max(1, (offset > 0 ? 4095 - centre : centre) - DEAD_ZONE);
  int value = (abs(offset) - DEAD_ZONE) * 100 / range;
  value = min(value, 100);
  return offset > 0 ? value : -value;
}

void centred(const char *text, int y, uint8_t size, uint16_t colour) {
  canvas.setTextSize(size);
  canvas.setTextColor(colour);
  canvas.setCursor(120 - (int)strlen(text) * 3 * size, y);
  canvas.print(text);
}

void setup() {
  Serial.begin(115200);
  pinMode(JOY_POWER, OUTPUT);
  digitalWrite(JOY_POWER, HIGH);
  pinMode(JOY_SW, INPUT_PULLUP);
  tft.begin();
  tft.fillScreen(BLACK);
  delay(300);
  centreX = average(JOY_X, 64);
  centreY = average(JOY_Y, 64);
  lastLoop = millis();
}

void loop() {
  unsigned long now = millis();
  maxGap = max(maxGap, now - lastLoop);
  lastLoop = now;
  while (Serial.available()) Serial.read();  // discard stats meant for pc_monitor

  int rawX = average(JOY_X, 8), rawY = average(JOY_Y, 8);
  bool pressed = digitalRead(JOY_SW) == LOW;
  int x = scaled(rawX, centreX), y = scaled(rawY, centreY);
  minX = min(minX, rawX); maxX = max(maxX, rawX);
  minY = min(minY, rawY); maxY = max(maxY, rawY);
  if (pressed && !wasPressed) presses++;
  wasPressed = pressed;
  char text[40];

  if (canvas.getBuffer()) {
    canvas.fillScreen(BLACK);
    canvas.drawCircle(120, 120, 118, GREY);
    canvas.drawFastHLine(70, 120, 100, GREY);
    canvas.drawFastVLine(120, 70, 100, GREY);
    canvas.fillCircle(120 + x / 2, 120 + y / 2, 10, pressed ? ORANGE : GREEN);
    snprintf(text, sizeof(text), "X %d  Y %d", x, y);
    centred(text, 185, 1, WHITE);
    snprintf(text, sizeof(text), "raw %d / %d", rawX, rawY);
    centred(text, 200, 1, GREY);
    centred(pressed ? "PRESSED" : "joystick", 35, 2, pressed ? ORANGE : WHITE);
    tft.drawRGBBitmap(0, 0, canvas.getBuffer(), 240, 240);
  }

  // USB writes block forever if the PC holds the port open without reading,
  // so only print when the whole line fits in the transmit buffer.
  if (millis() - lastPrint > 250) {
    lastPrint = millis();
    char report[64];
    int length = snprintf(report, sizeof(report), "R %d %d %d X %d-%d Y %d-%d P %d G %lu\n",
                          rawX, rawY, pressed, minX, maxX, minY, maxY, presses, maxGap);
    if (length > 0 && length < (int)sizeof(report) && Serial.availableForWrite() >= length) {
      Serial.write((const uint8_t *)report, length);
    }
  }
  delay(10);
}
