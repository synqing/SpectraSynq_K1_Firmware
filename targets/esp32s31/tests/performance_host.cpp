// Host regression for the actual Tab5 and G02 Performance v1 protocol endpoints.
// Stubs below replace the ATT queues and FE actuator/storage hooks.
#include "k1_fe_performance_v1.h"
#include "ssq/performance_midi.hpp"
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <vector>

namespace {
using Packet = std::array<uint8_t, 17>;
struct Bench {
    k1perf::Session receiver;
    ssq::PerformanceMidi dashboard;
    ssq::Link link{};
    std::deque<Packet> outbound, inbound;
    std::vector<k1dash::Record> commands;
    uint16_t values[4]{0, 5000, 8000, 6000};
    unsigned saves{}, recalls{}, applies{};
    int top{11}, bottom{22};
    std::array<std::array<int,2>,5> shows{};
    bool fail_save{}, admitted{};
    int recall_result{1};
    uint32_t now{1100};

    Bench() {
        k1perf::Hooks hooks{};
        hooks.ctx = this;
        hooks.read = [](void* p,uint16_t (&out)[4]) {
            std::copy_n(static_cast<Bench*>(p)->values,4,out);
            return true;
        };
        hooks.apply = [](void* p,uint8_t op,uint16_t raw) {
            auto& b=*static_cast<Bench*>(p);
            if(op>=0x21 && op<=0x23) {
                b.values[op-0x20]=raw;
                ++b.applies;
                return true;
            }
            if(raw<1 || raw>5) return false;
            if(op==0x25) {
                if(b.fail_save) return false;
                b.shows[raw-1]={b.top,b.bottom};
                b.values[0]|=1u<<(raw-1);
                ++b.saves;
                return true;
            }
            if(op==0x24 && (b.values[0] & (1u<<(raw-1)))) {
                b.top=b.shows[raw-1][0]; b.bottom=b.shows[raw-1][1]; ++b.recalls;
                return true;
            }
            return false;
        };
        hooks.emit = [](void* p,const k1dash::Record& r) {
            auto& b=*static_cast<Bench*>(p);
            uint8_t bytes[17]; k1dash::encode(r,b.now,bytes,0xbc);
            Packet packet{};std::copy_n(bytes,packet.size(),packet.begin());
            b.inbound.push_back(packet);return true;
        };
        hooks.space = [](void*) -> unsigned {return 32;};
        hooks.recall_result=[](void* p){return static_cast<Bench*>(p)->recall_result;};
        receiver.configure(hooks);
        link.context=this;
        link.ready=[](void* p){return static_cast<Bench*>(p)->admitted;};
        link.send=[](void* p,const uint8_t* bytes,unsigned len) {
            auto& b=*static_cast<Bench*>(p);
            if(!b.admitted || !ssq::performance_command_packet(bytes,len)) return false;
            Packet packet{};std::copy_n(bytes,len,packet.begin());
            b.outbound.push_back(packet);return true;
        };
    }
    void receive_commands() {
        while(!outbound.empty()) {
            const auto packet=outbound.front();outbound.pop_front();
            k1dash::Record r{};assert(k1dash::decode(packet.data(),packet.size(),&r,0xbc));
            commands.push_back(r);receiver.record(r);
        }
    }
    void pump(unsigned duration) {
        for(unsigned i=0;i<duration;i+=10) {
            now+=10;
            dashboard.tick(link,now);receive_commands();receiver.poll(now);
            while(!inbound.empty()) {
                const auto packet=inbound.front();inbound.pop_front();
                dashboard.ingest(packet.data(),packet.size(),now);
            }
        }
    }
    void connect(uint8_t mask) {admitted=true;receiver.begin(mask);pump(1300);}
    void disconnect() {
        admitted=false;receiver.begin(0);outbound.clear();inbound.clear();dashboard.reset();
        dashboard.tick(link,++now);
    }
};
}
int main() {
    Bench b;
    assert(!b.dashboard.action(b.link,true,1,b.now));
    b.connect(15);
    for(unsigned i=0;i<4;++i) {
        assert(b.dashboard.known(i));assert(b.dashboard.value(i)==b.values[i]);
    }
    for(unsigned i=1;i<4;++i) {
        auto before=b.values[i];assert(b.dashboard.nudge(b.link,i,1,b.now));b.pump(200);
        assert(b.values[i]>before && b.dashboard.value(i)==b.values[i] && !b.dashboard.busy(i));
    }
    assert(b.applies==3 && !b.dashboard.action(b.link,false,1,b.now));
    assert(b.dashboard.action(b.link,true,3,b.now));
    // Duplicate delivery of the same application record must not repeat storage writes.
    assert(b.outbound.size()==1);const Packet first_save=b.outbound.front();
    b.outbound.push_back(first_save);b.pump(1400);
    assert(b.saves==1 && b.dashboard.value(0)==4);
    b.top=80;b.bottom=20;b.fail_save=true;
    assert(b.dashboard.action(b.link,true,3,b.now));b.pump(250);
    assert(b.saves==1 && b.dashboard.rejected(0));
    b.fail_save=false;
    b.recall_result=0;
    assert(b.dashboard.action(b.link,false,3,b.now));b.pump(200);
    assert(b.dashboard.busy(0) && !b.dashboard.action(b.link,true,3,b.now));
    b.recall_result=1;b.pump(1400);
    assert(b.recalls==1 && b.top==11 && b.bottom==22 && b.dashboard.value(0)==4);
    // Loss after submitting to ATT, before the packet reaches G02: a new connection cannot replay it.
    assert(b.dashboard.action(b.link,true,1,b.now));b.disconnect();b.connect(15);
    assert(b.saves==1 && b.dashboard.value(0)==4);
    // Applied on G02, reply lost: reconnect must re-read occupancy without repeating the write.
    assert(b.dashboard.action(b.link,true,5,b.now));b.receive_commands();b.receiver.poll(b.now);
    assert(b.saves==2);b.disconnect();b.connect(15);
    assert(b.saves==2 && b.dashboard.value(0)==20);
    // A local timeout after an ACK loss causes a read-only snapshot. No automatic SAVE retry.
    assert(b.dashboard.action(b.link,true,2,b.now));b.receive_commands();b.receiver.poll(b.now);
    assert(b.saves==3);b.inbound.clear();b.pump(4400);
    assert(b.saves==3 && b.dashboard.known(0) && b.dashboard.value(0)==22);
    b.recall_result=-1;
    assert(b.dashboard.action(b.link,false,3,b.now));b.pump(300);
    assert(!b.dashboard.busy(0) && b.dashboard.rejected(0));
    b.disconnect();b.connect(14);
    assert(!b.dashboard.known(0) && !b.dashboard.action(b.link,true,3,b.now));
    assert(b.dashboard.known(1) && b.dashboard.known(2) && b.dashboard.known(3));
    b.disconnect();b.connect(7);
    assert(!b.dashboard.known(3) && !b.dashboard.nudge(b.link,3,1,b.now));
    std::puts("PASS paired production MIDI endpoints: four negotiated controls, save/recall, rejection, disconnect before and after save, no replay, reduced capability mask");
}
