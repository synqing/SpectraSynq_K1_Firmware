#include <cstdint>
#include <cassert>
#include <array>
struct CRGB {uint8_t r{},g{},b{}; CRGB()=default; CRGB(uint8_t r,uint8_t g,uint8_t b):r(r),g(g),b(b){}};
#include "k1_bloom_streak_overlay.h"
int main() {
  const CRGB pulse{255,0,0}, quiet{};
  std::array<CRGB,128> image{};
  K1BloomStreakOverlay top{},bottom{};
  top.draw(image.data(),pulse,0,2,0);
  for(auto p:image) assert(!p.r);
  top.draw(image.data(),pulse,1,2,10000);
  assert(image[63].r==255 && image[62].r==0);
  image={};
  bottom.draw(image.data(),pulse,12,2,10000);
  assert(image[52].r==255 && image[53].r==255 && image[54].r==128 && !image[51].r && !image[64].r);
  image={};
  top.draw(image.data(),quiet,1,2,16000); assert(image[62].r>0);
  image={};
  top.draw(image.data(),pulse,12,0,22000);
  for(auto p:image)assert(!p.r);
  image[53]=CRGB(0,255,0);
  bottom.draw(image.data(),quiet,12,2,400000);
  assert(image[53].g==255);
  for(auto p:image)assert(!p.r);
}
