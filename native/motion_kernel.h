#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#if defined(__aarch64__) && defined(__ARM_NEON)
#include <arm_neon.h>
#endif
namespace neon {
constexpr int capacity=100;
struct V { float x=0,y=0; V operator+(V b)const{return {x+b.x,y+b.y};} V operator-(V b)const{return {x-b.x,y-b.y};} V operator*(float k)const{return {x*k,y*k};} };
enum Shape { fish,shark,orca,whale,dolphin,seal,squid,shrimp,jelly,clownfish,seahorse,octopus,krill,crab,hermit,turtle,coral,anemone,starfish,snail,seaweed,phyto,zoo,humpback,pilot,sperm };
inline V desired(int shape,double speed,double phase,double dir,double now) {
    const double t=now+phase*4.0;
    auto v=[](double x,double y){return V{float(x),float(y)};};
    if(shape==coral||shape==anemone||shape==seaweed)return {};
    if(shape==crab||shape==hermit||shape==starfish||shape==snail||shape==shrimp||shape==octopus) {
        double bounce=shape==shrimp?std::max(0.0,std::sin(t*2.8)):0;
        return v(dir*speed*(0.35+0.65*std::abs(std::sin(t*0.7))),-speed*bounce*0.8);
    }
    switch(shape){
        case jelly:return v(dir*speed*.45,-speed*(.15+.55*std::max(0.0,std::sin(t*2.5))));
        case squid:return v(dir*speed*(.35+1.15*std::max(0.0,std::sin(t*3.0))),std::sin(t*1.6)*speed*.45);
        case seahorse:return v(dir*speed*.5,std::sin(t*1.2)*speed*.65);
        case phyto:case zoo:return v(dir*speed*.6,std::sin(t*.7)*speed*.7);
        case whale:case humpback:case sperm:return v(dir*speed,std::sin(t*.28)*speed*.2);
        case dolphin:case pilot:return v(dir*speed*(.7+.3*std::abs(std::sin(t))),std::sin(t*1.4)*speed*.55);
        case turtle:case seal:return v(dir*speed,std::sin(t*.65)*speed*.42);
        default:return v(dir*speed,std::sin(t*.8)*speed*.28);
    }
}
struct Snapshot {
    int n=0;
    std::array<float,capacity> x{},y{},vx{},vy{};
    std::array<int32_t,capacity> shape{},species{},diet{},flags{};
};
// flags: predator=1 hungry=2 schooling=4 escape=8 eligible=16 selected=32
struct Steering { V v; bool flee=false; };
inline Steering neighbors(const Snapshot &s,int i,bool simd=true) {
    Steering out{};
    if(!(s.flags[i]&16))return out;
    V center{},alignment{},repel{};
    int count=0;
    auto visit=[&](int j,float d2){
        if(j==i||d2>=27225.f)return;
        V d{s.x[j]-s.x[i],s.y[j]-s.y[i]};
        bool same=s.species[i]==s.species[j];
        if((s.flags[i]&8)&&!same&&(s.flags[j]&3)==3&&(uint32_t(s.diet[j])&(1u<<s.shape[i]))&&d2>.0001f){
            float dist=std::sqrt(d2);
            out.v=out.v-d*((165.f-dist)*1.8f/dist);
            out.flee=true;
        }
        if(!(s.flags[i]&4)||!same||d2>=13225.f)return;
        ++count;center=center+V{s.x[j],s.y[j]};alignment=alignment+V{s.vx[j],s.vy[j]};
        if(d2<1444.f&&d2>.0001f){float dist=std::sqrt(d2);repel=repel-d*((38.f-dist)/dist);}
    };
    int j=0;
#if defined(__aarch64__) && defined(__ARM_NEON)
    if(simd){
        float32x4_t px=vdupq_n_f32(s.x[i]),py=vdupq_n_f32(s.y[i]);
        for(;j+4<=s.n;j+=4){
            auto dx=vsubq_f32(vld1q_f32(s.x.data()+j),px);
            auto dy=vsubq_f32(vld1q_f32(s.y.data()+j),py);
            float dist[4];vst1q_f32(dist,vaddq_f32(vmulq_f32(dx,dx),vmulq_f32(dy,dy)));
            for(int k=0;k<4;++k)visit(j+k,dist[k]);
        }
    }
#else
    (void)simd;
#endif
    for(;j<s.n;++j){float dx=s.x[j]-s.x[i],dy=s.y[j]-s.y[i];visit(j,dx*dx+dy*dy);}
    if(count){float n=float(count);out.v=out.v+(center*(1.f/n)-V{s.x[i],s.y[i]})*.6f+(alignment*(1.f/n)-V{s.vx[i],s.vy[i]})*.7f+repel*2.f;}
    return out;
}
}
