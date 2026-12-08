// Off-screen 240x240 canvas that fits boards without PSRAM.
// It allocates the whole frame if it can, otherwise draws it in horizontal bands:
// render() calls the drawing function once per band, so that function must draw
// the same frame each time it is called. Rotation is not supported.
#pragma once
#include <Adafruit_GFX.h>
#include <Adafruit_SPITFT.h>

class BandCanvas : public Adafruit_GFX {
 public:
  explicit BandCanvas(int16_t size = 240) : Adafruit_GFX(size, size) {}

  // Returns false if not even an eighth of the frame fits in memory.
  bool begin() {
    for (int bands = 1; bands <= 8; bands *= 2) {
      bandHeight = HEIGHT / bands;
      buffer = static_cast<uint16_t *>(malloc(sizeof(uint16_t) * WIDTH * bandHeight));
      if (buffer) return true;
    }
    return false;
  }

  template <typename Draw>
  void render(Adafruit_SPITFT &tft, Draw draw) {
    for (top = 0; top < HEIGHT; top += bandHeight) {
      draw();
      tft.drawRGBBitmap(0, top, buffer, WIDTH, min<int16_t>(bandHeight, HEIGHT - top));
    }
    top = 0;
  }

  void drawPixel(int16_t x, int16_t y, uint16_t colour) override {
    y -= top;
    if (x < 0 || x >= WIDTH || y < 0 || y >= bandHeight) return;
    buffer[y * WIDTH + x] = colour;
  }

  void fillRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t colour) override {
    y -= top;
    if (w < 0) { x += w + 1; w = -w; }
    if (h < 0) { y += h + 1; h = -h; }
    int16_t x0 = max<int16_t>(x, 0), x1 = min<int16_t>(x + w, WIDTH);
    int16_t y0 = max<int16_t>(y, 0), y1 = min<int16_t>(y + h, bandHeight);
    for (int16_t row = y0; row < y1; row++) {
      uint16_t *p = buffer + row * WIDTH;
      for (int16_t col = x0; col < x1; col++) p[col] = colour;
    }
  }

  void drawFastHLine(int16_t x, int16_t y, int16_t w, uint16_t colour) override {
    fillRect(x, y, w, 1, colour);
  }

  void drawFastVLine(int16_t x, int16_t y, int16_t h, uint16_t colour) override {
    fillRect(x, y, 1, h, colour);
  }

  void fillScreen(uint16_t colour) override {
    for (size_t i = 0; i < (size_t)WIDTH * bandHeight; i++) buffer[i] = colour;
  }

 private:
  uint16_t *buffer = nullptr;
  int16_t bandHeight = 0;
  int16_t top = 0;  // frame row of the band's first row
};
