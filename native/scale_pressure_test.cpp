#include "motion_kernel.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cmath>
int main(){
    using namespace neon;
    using clock=std::chrono::steady_clock;
    constexpr int ticks=120;
    for(const int n:{100,200,300,500,1000}){
        Snapshot s; FoodIndex f; NeighborIndex index;
        assert(s.ensure(n)); s.n=n;
        const int food=std::min(n*2,FoodIndex::capacity_food);
        assert(f.ensure(food));
        for(int i=0;i<n;++i){
            s.x[i]=float(i*17%1280);s.y[i]=float(i*29%720);
            s.shape[i]=fish;s.species[i]=i%5;s.flags[i]=52;
        }
        for(int i=0;i<food;++i){f.pos[i]={float(i*73%1280),float(i*97%720)};f.kind[i]=i%5;}
        std::array<long long,ticks> us{};
        std::array<V,capacity> next{};
        size_t high=0; double checksum=0;
        for(int tick=0;tick<ticks;++tick){
            const auto begin=clock::now();
            index.rebuild(s); f.rebuild(food);
            assert(s.n==n&&f.n==food&&index.order.size()==size_t(n));
            for(int i=0;i<n;++i){
                const auto steer=index.solve(s,i);
                const auto desired_v=desired(s.shape[i],30.,i*.01,1.,tick/30.);
                const V v=desired_v+steer.v*.01f;
                next[i]=v;
                assert(std::isfinite(v.x)&&std::isfinite(v.y));
                const int nearest=f.nearest({s.x[i],s.y[i]},31,true);
                assert(nearest>=-1&&nearest<food);
                checksum+=v.x+v.y+nearest;
            }
            for(int i=0;i<n;++i){
                s.vx[i]=next[i].x;s.vy[i]=next[i].y;
                s.x[i]=std::fmod(s.x[i]+next[i].x/30.f+1280.f,1280.f);
                s.y[i]=std::fmod(s.y[i]+next[i].y/30.f+720.f,720.f);
            }
            us[tick]=std::chrono::duration_cast<std::chrono::microseconds>(clock::now()-begin).count();
            const size_t bytes=s.allocated_bytes()+f.allocated_bytes()+index.order.capacity()*sizeof(int);
            if(tick==0)high=bytes;
            else assert(bytes==high);
        }
        std::sort(us.begin(),us.end());
        assert(std::isfinite(checksum)&&s.n==n);
        assert(!scale_admits(0,0,0,n)||n<=release_residents);
        std::printf("{\"kind\":\"native_kernel_only\",\"rows\":%d,\"ticks\":%d,\"p50Us\":%lld,\"p95Us\":%lld,\"maxUs\":%lld,\"vectorPayloadBytes\":%zu,\"checksum\":%.6f,\"releaseCertified\":false}\n",n,ticks,us[59],us[113],us.back(),high,checksum);
    }
}
