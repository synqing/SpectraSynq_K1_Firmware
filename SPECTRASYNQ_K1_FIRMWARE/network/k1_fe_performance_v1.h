// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "k1_fe_dashboard_v1.h"

namespace k1perf {
constexpr uint8_t status = 0xbc;
struct Hooks {
  void* ctx;
  bool (*read)(void*, uint16_t (&)[4]);
  bool (*apply)(void*, uint8_t op, uint16_t raw);
  bool (*emit)(void*, const k1dash::Record&);
  unsigned (*space)(void*);
  int (*recall_result)(void*){};
};
class Session {
 public:
  void configure(Hooks hooks) { hooks_ = hooks; }
  void begin(uint8_t mask) {
    mask_ = mask; welcomed_ = false; synced_ = false; offered_ = false;
    seq_ = 0; last_poll_ = 0; recall_ = {};
    for (auto& item : seen_) item = {};
  }
  void lost() { synced_ = false; }
  void record(const k1dash::Record& r) {
    if (!mask_) return;
    if (r.op == 2 && r.tag == 128 && r.value == mask_) {
      welcomed_ = true; synced_ = false; return;
    }
    if (!welcomed_) return;
    if (r.op == 5 && r.tag == 0 && r.value == mask_) { synced_ = false; return; }
    if (!synced_ || r.tag == 0 || r.op < 0x21 || r.op > 0x25) return;
    const unsigned i = r.op - 0x20;
    if (!(mask_ & (1u << (i < 4 ? i : 0)))) { send(0x40+i,r.tag,1); return; }
    if (i >= 4 && (r.value < 1 || r.value > 5)) { send(0x40+i,r.tag,2); return; }
    auto& prev = seen_[i-1];
    if (prev.token == r.tag && now_ - prev.ms < 5000) {
      if (prev.raw == r.value) send(prev.reply.op,prev.reply.tag,prev.reply.value);
      else send(0x40+i,r.tag,2);
      return;
    }
    uint16_t values[4]{};
    if (recall_.tag && i >= 4) {
      if (r.op != recall_.op || r.tag != recall_.tag || r.value != recall_.value) send(0x40+i,r.tag,3);
      return;
    }
    bool ok = hooks_.apply(hooks_.ctx,r.op,r.value);
    if (ok && i == 4 && hooks_.recall_result) { recall_ = r; recall_at_ = now_; return; }
    if (ok && i < 4) ok = hooks_.read(hooks_.ctx, values);
    const uint16_t actual = !ok ? 3 : i >= 4 ? r.value : values[i];
    k1dash::Record reply{static_cast<uint8_t>((ok ? 0x30 : 0x40)+i),r.tag,actual};
    prev = {r.tag,r.value,reply,now_};
    if (ok && i < 4) published_[i] = actual;
    send(reply.op,reply.tag,reply.value);
  }
  void poll(uint32_t now) {
    now_ = now;
    if (!mask_) return;
    if (recall_.tag) {
      int r = hooks_.recall_result(hooks_.ctx);
      if (!r && now-recall_at_ > 1600) r = -1;
      if (r) {
        k1dash::Record reply{static_cast<uint8_t>(r>0?0x34:0x44),recall_.tag,
                             static_cast<uint16_t>(r>0?recall_.value:3)};
        seen_[3] = {recall_.tag,recall_.value,reply,now};
        recall_ = {};
        send(reply.op,reply.tag,reply.value);
      }
    }
    if (!welcomed_) {
      if ((!offered_ || now-last_offer_ >= 1500) && hooks_.space(hooks_.ctx)>=1) {
        offered_ = send(1,128,mask_); last_offer_=now;
      }
      return;
    }
    if (synced_ && now-last_poll_ < 100) return;
    if (!synced_ && hooks_.space(hooks_.ctx)<8) return;
    last_poll_=now;
    uint16_t values[4]{};
    if (!hooks_.read(hooks_.ctx,values)) return;
    if (!synced_) {
      seq_ = seq_ % 16383 + 1;
      if (!send(3,seq_,mask_)) return;
      for (unsigned i=0;i<4;++i)
        if ((mask_ & (1u<<i)) && !send(0x10+i,seq_,values[i])) return;
      if (!send(4,seq_,mask_)) return;
      synced_=true;
    } else {
      for (unsigned i=0;i<4;++i) {
        if ((mask_ & (1u<<i)) && published_[i]!=values[i] && !send(0x30+i,0,values[i])) return;
      }
    }
    for (unsigned i=0;i<4;++i) published_[i]=values[i];
  }
 private:
  bool send(uint8_t op,uint16_t tag,uint16_t raw) {
    if (hooks_.emit(hooks_.ctx,{op,tag,raw})) return true;
    synced_=false; return false;
  }
  struct Seen {uint16_t token,raw; k1dash::Record reply; uint32_t ms;};
  Seen seen_[5]{};
  k1dash::Record recall_{};
  uint32_t recall_at_{}, now_{};
  Hooks hooks_{};
  uint16_t seq_{},published_[4]{};
  uint8_t mask_{};
  uint32_t last_offer_{},last_poll_{};
  bool welcomed_{},synced_{},offered_{};
};
}
