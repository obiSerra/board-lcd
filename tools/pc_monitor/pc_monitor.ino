// PC monitor: shows CPU, GPU and RAM usage sent over USB serial by host.py.
// Protocol, one line per update, -1 = unavailable:
//   S,<cpu %>,<cpu C>,<gpu %>,<gpu C>,<ram used MB>,<ram total MB>
// and, from host.py's web page, a layout change:
//   C,<page 0-3: overview cpu gpu ram>,<graph 0/1>,<refresh 0-2: every 1, 2, 5 s>
// Joystick (optional, Nano ESP32 only; leave it alone during startup):
//   left/right = page, up/down = display refresh, press = graph, long press = overview
// Don't print to Serial here: USB writes block forever if the PC never reads them.
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_GC9A01A.h>
#include <BandCanvas.h>
#include <LcdBoard.h>

const uint16_t BLACK = 0x0000, WHITE = 0xFFFF, GREY = 0x8410, TRACK = 0x18E3;
const uint16_t CPU_COLOUR = 0x05FF, GPU_COLOUR = 0x77E0, RAM_COLOUR = 0xFD20, HOT = 0xF800;
const int HOT_C = 85;
const unsigned long STALE_MS = 5000;

Adafruit_GC9A01A tft(TFT_CS, TFT_DC, TFT_RST);
BandCanvas canvas;  // draw off-screen, then push, to avoid flicker

int cpu = -1, cpuTemp = -1, gpu = -1, gpuTemp = -1, ramUsed = -1, ramTotal = -1;
unsigned long lastData = 0;
bool haveData = false, waitingShown = false;

enum { OVERVIEW, CPU_PAGE, GPU_PAGE, RAM_PAGE, PAGE_COUNT };
int page = OVERVIEW;
bool graphView = false;
const int REFRESH_S[] = {1, 2, 5};
int refreshIndex = 0;
unsigned long lastDraw = 0, overlayUntil = 0;

const int HISTORY = 120;             // samples kept, one per line received
int8_t history[3][HISTORY];          // cpu, gpu, ram; -1 = unavailable
int historyCount = 0, historyNext = 0;

bool showOverlay = false;  // fixed per frame, since bands are drawn at different times

bool joystickPresent = false;
int centreX = 0, centreY = 0;
bool stickArmed = true;
bool buttonRaw = false, buttonDown = false, longDone = false;
unsigned long buttonChanged = 0, pressedAt = 0;

char line[64];
size_t lineLen = 0;
bool overflow = false;

void centred(const char *text, int y, uint8_t size, uint16_t colour) {
  canvas.setTextSize(size);
  canvas.setTextColor(colour);
  canvas.setCursor(120 - (int)strlen(text) * 3 * size, y);
  canvas.print(text);
}

// Arc from 12 o'clock, clockwise, in 3-degree segments.
void arc(int degrees, int outer, int inner, uint16_t colour) {
  for (int a = 0; a < degrees; a += 3) {
    float p = (a - 90) * DEG_TO_RAD, q = (min(a + 3, degrees) - 90) * DEG_TO_RAD;
    int x0 = lroundf(120 + outer * cosf(p)), y0 = lroundf(120 + outer * sinf(p));
    int x1 = lroundf(120 + inner * cosf(p)), y1 = lroundf(120 + inner * sinf(p));
    int x2 = lroundf(120 + outer * cosf(q)), y2 = lroundf(120 + outer * sinf(q));
    int x3 = lroundf(120 + inner * cosf(q)), y3 = lroundf(120 + inner * sinf(q));
    canvas.fillTriangle(x0, y0, x1, y1, x2, y2, colour);
    canvas.fillTriangle(x1, y1, x2, y2, x3, y3, colour);
  }
}

void ring(int percent, int outer, uint16_t colour) {
  arc(360, outer, outer - 11, TRACK);
  arc(constrain(percent, 0, 100) * 360 / 100, outer, outer - 11, colour);
}

void metric(const char *name, int percent, const char *detail, int y, uint16_t colour,
            uint16_t detailColour) {
  char text[16];
  if (percent < 0) snprintf(text, sizeof(text), "%s --", name);
  else snprintf(text, sizeof(text), "%s %d%%", name, constrain(percent, 0, 100));
  centred(text, y, 2, colour);
  centred(detail, y + 18, 1, detailColour);
}

void tempText(char *out, size_t size, int temp) {
  if (temp < 0) snprintf(out, size, "-- C");
  else snprintf(out, size, "%d C", temp);
}

int ramPercent() {
  return (ramTotal > 0 && ramUsed >= 0) ? (int)(100LL * ramUsed / ramTotal) : -1;
}

int percentOf(int which) {  // 0 cpu, 1 gpu, 2 ram
  return which == 0 ? cpu : which == 1 ? gpu : ramPercent();
}

uint16_t colourOf(int which) {
  return which == 0 ? CPU_COLOUR : which == 1 ? GPU_COLOUR : RAM_COLOUR;
}

const char *nameOf(int which) {
  return which == 0 ? "CPU" : which == 1 ? "GPU" : "RAM";
}

uint16_t detailOf(int which, char *out, size_t size) {  // returns its colour
  if (which == 2) {
    if (ramPercent() < 0) snprintf(out, size, "-- GB");
    else snprintf(out, size, "%.1f/%.0f GB", ramUsed / 1024.0, ramTotal / 1024.0);
    return WHITE;
  }
  int temp = which == 0 ? cpuTemp : gpuTemp;
  tempText(out, size, temp);
  return temp >= HOT_C ? HOT : WHITE;
}

void recordHistory() {
  for (int i = 0; i < 3; i++) history[i][historyNext] = constrain(percentOf(i), -1, 100);
  historyNext = (historyNext + 1) % HISTORY;
  historyCount = min(historyCount + 1, HISTORY);
}

void plot(int which) {
  const int left = 40, bottom = 165, width = 160, height = 90;
  int previousX = 0, previousY = 0;
  bool joined = false;
  for (int i = 0; i < historyCount; i++) {
    int value = history[which][(historyNext - historyCount + i + HISTORY) % HISTORY];
    if (value < 0) { joined = false; continue; }
    int x = left + width * (HISTORY - historyCount + i) / (HISTORY - 1);
    int y = bottom - height * value / 100;
    if (joined) canvas.drawLine(previousX, previousY, x, y, colourOf(which));
    else canvas.drawPixel(x, y, colourOf(which));
    previousX = x; previousY = y; joined = true;
  }
}

void drawFooter(int y) {
  if (showOverlay) {
    char text[16];
    snprintf(text, sizeof(text), "every %d s", REFRESH_S[refreshIndex]);
    centred(text, y - 3, 1, WHITE);
    return;
  }
  for (int i = 0; i < PAGE_COUNT; i++) {
    canvas.fillCircle(102 + i * 12, y, 3, i == page ? WHITE : TRACK);
  }
}

void paintStats() {
  char text[24], detail[24];
  int which = page - 1;  // metric of a detail page
  canvas.fillScreen(BLACK);
  if (graphView) {
    if (page == OVERVIEW) {
      for (int i = 0; i < 3; i++) {
        canvas.setTextSize(1);
        canvas.setTextColor(colourOf(i));
        canvas.setCursor(75 + i * 36, 50);
        canvas.print(nameOf(i));
      }
    } else {
      if (percentOf(which) < 0) snprintf(text, sizeof(text), "%s --", nameOf(which));
      else snprintf(text, sizeof(text), "%s %d%%", nameOf(which), percentOf(which));
      centred(text, 45, 2, colourOf(which));
    }
    for (int i = 0; i <= 2; i++) canvas.drawFastHLine(40, 75 + i * 45, 161, TRACK);
    if (page == OVERVIEW) for (int i = 0; i < 3; i++) plot(i);
    else plot(which);
    drawFooter(190);
  } else if (page == OVERVIEW) {
    for (int i = 0; i < 3; i++) {
      ring(percentOf(i), 118 - 14 * i, colourOf(i));
      uint16_t detailColour = detailOf(i, detail, sizeof(detail));
      metric(nameOf(i), percentOf(i), detail, 72 + 35 * i, colourOf(i), detailColour);
    }
    drawFooter(185);
  } else {
    ring(percentOf(which), 118, colourOf(which));
    centred(nameOf(which), 55, 3, colourOf(which));
    if (percentOf(which) < 0) snprintf(text, sizeof(text), "--");
    else snprintf(text, sizeof(text), "%d%%", constrain(percentOf(which), 0, 100));
    centred(text, 95, 5, WHITE);
    uint16_t detailColour = detailOf(which, detail, sizeof(detail));
    centred(detail, 152, 2, detailColour);
    drawFooter(195);
  }
}

void drawStats() {
  lastDraw = millis();
  showOverlay = (long)(overlayUntil - lastDraw) > 0;
  canvas.render(tft, paintStats);
}

void drawWaiting() {
  canvas.render(tft, [] {
    canvas.fillScreen(BLACK);
    centred("PC Monitor", 95, 2, WHITE);
    centred("waiting for data...", 125, 1, GREY);
  });
}

void handleLine() {
  int v[6], used = 0;
  if (sscanf(line, "C,%d,%d,%d%n", &v[0], &v[1], &v[2], &used) == 3 && line[used] == '\0') {
    if (v[0] < 0 || v[0] >= PAGE_COUNT || v[1] < 0 || v[1] > 1 || v[2] < 0 || v[2] > 2) return;
    if (v[2] != refreshIndex) overlayUntil = millis() + 1500;
    page = v[0];
    graphView = v[1];
    refreshIndex = v[2];
    if (haveData && !waitingShown) drawStats();
    return;
  }
  if (sscanf(line, "S,%d,%d,%d,%d,%d,%d%n", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &used) != 6) return;
  if (line[used] != '\0') return;
  cpu = v[0]; cpuTemp = v[1]; gpu = v[2]; gpuTemp = v[3]; ramUsed = v[4]; ramTotal = v[5];
  lastData = millis();
  haveData = true;
  recordHistory();
  // The 500 ms margin keeps "every N s" in step with one line per second.
  if (waitingShown || millis() - lastDraw + 500 >= REFRESH_S[refreshIndex] * 1000UL) drawStats();
  waitingShown = false;
}

int average(int pin, int count) {
  long sum = 0;
  for (int i = 0; i < count; i++) sum += analogRead(pin);
  return sum / count;
}

void startJoystick() {
#ifdef HAS_JOYSTICK
  pinMode(JOY_POWER, OUTPUT);
  digitalWrite(JOY_POWER, HIGH);
  pinMode(JOY_SW, INPUT_PULLUP);
  delay(300);
  centreX = average(JOY_X, 64);
  centreY = average(JOY_Y, 64);
  joystickPresent = centreX > 1200 && centreX < 2900 && centreY > 1200 && centreY < 2900;
#endif
}

// -100..100 relative to the calibrated centre.
int axis(int pin, int centre) {
  int offset = average(pin, 4) - centre;
  return constrain(offset * 100 / (offset > 0 ? 4095 - centre : centre), -100, 100);
}

// Returns true if something on screen should change.
bool pollJoystick() {
#ifndef HAS_JOYSTICK
  return false;
#else
  if (!joystickPresent) return false;
  bool changed = false;
  unsigned long now = millis();

  int x = axis(JOY_X, centreX), y = axis(JOY_Y, centreY);
  if (stickArmed && max(abs(x), abs(y)) > 60) {
    stickArmed = false;  // one step per push
    if (abs(x) >= abs(y)) {
      page = (page + (x > 0 ? 1 : PAGE_COUNT - 1)) % PAGE_COUNT;
    } else {
      refreshIndex = constrain(refreshIndex + (y > 0 ? 1 : -1), 0, 2);  // up = faster
      overlayUntil = now + 1500;
    }
    changed = true;
  } else if (max(abs(x), abs(y)) < 30) {
    stickArmed = true;
  }

  bool raw = digitalRead(JOY_SW) == LOW;
  if (raw != buttonRaw) {
    buttonRaw = raw;
    buttonChanged = now;
  } else if (raw != buttonDown && now - buttonChanged > 30) {
    buttonDown = raw;
    if (buttonDown) {
      pressedAt = now;
      longDone = false;
    } else if (!longDone) {
      graphView = !graphView;
      changed = true;
    }
  }
  if (buttonDown && !longDone && now - pressedAt > 700) {
    longDone = true;
    page = OVERVIEW;
    graphView = false;
    changed = true;
  }
  return changed;
#endif
}

void setup() {
  Serial.begin(115200);
  tft.begin();
  tft.fillScreen(BLACK);
  startJoystick();
  if (!canvas.begin()) {
    tft.fillScreen(BLACK);
    tft.setTextColor(WHITE);
    tft.setCursor(80, 116);
    tft.print("Out of memory");
    while (true) delay(1000);
  }
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      line[lineLen] = '\0';
      if (lineLen && !overflow) handleLine();
      lineLen = 0;
      overflow = false;
    } else if (lineLen < sizeof(line) - 1) {
      line[lineLen++] = c;
    } else {
      overflow = true;
    }
  }
  if (!waitingShown && (!haveData || millis() - lastData > STALE_MS)) {
    drawWaiting();
    waitingShown = true;
  }
  bool changed = pollJoystick();
  if (overlayUntil && (long)(millis() - overlayUntil) >= 0) {
    overlayUntil = 0;
    changed = true;
  }
  if (changed && haveData && !waitingShown) drawStats();
  delay(5);
}
