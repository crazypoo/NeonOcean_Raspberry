#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>
#include "capacity_limits.h"
#if defined(__aarch64__) && defined(__ARM_NEON)
#include <arm_neon.h>
#endif
namespace neon {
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
    std::vector<float> x,y,vx,vy;
    std::vector<int32_t> shape,species,diet,flags;
    Snapshot(){ensure(initial_capacity);}
    bool ensure(int count){
        if(count<0||count>capacity)return false;
        if(size_t(count)<=x.size())return true;
        const int target=scale_bucket(count,initial_capacity,capacity);
        x.reserve(target);y.reserve(target);vx.reserve(target);vy.reserve(target);
        shape.reserve(target);species.reserve(target);diet.reserve(target);flags.reserve(target);
        x.resize(target);y.resize(target);vx.resize(target);vy.resize(target);
        shape.resize(target);species.resize(target);diet.resize(target);flags.resize(target);
        return true;
    }
    bool valid_size()const{
        return n>=0&&n<=capacity&&size_t(n)<=x.size()&&size_t(n)<=y.size()&&
            size_t(n)<=vx.size()&&size_t(n)<=vy.size()&&size_t(n)<=shape.size()&&
            size_t(n)<=species.size()&&size_t(n)<=diet.size()&&size_t(n)<=flags.size();
    }
    size_t allocated_bytes()const{
        return (x.capacity()+y.capacity()+vx.capacity()+vy.capacity())*sizeof(float)+
            (shape.capacity()+species.capacity()+diet.capacity()+flags.capacity())*sizeof(int32_t);
    }
};
// flags: predator=1 hungry=2 schooling=4 escape=8 eligible=16 selected=32
struct Steering { V v; bool flee=false; };
inline Steering neighbors(const Snapshot &s,int i,bool simd=true,const int *indices=nullptr,int count_indices=0,const uint8_t *exact_threats=nullptr) {
    Steering out{};
    if(!s.valid_size()||i<0||i>=s.n||s.shape[i]<0||s.shape[i]>=32||
       count_indices<0||count_indices>s.n||(count_indices>0&&!indices)||!(s.flags[i]&16))return out;
    V center{},alignment{},repel{};
    int count=0;
    auto visit=[&](int j,float d2){
        if(j==i||d2>=27225.f)return;
        V d{s.x[j]-s.x[i],s.y[j]-s.y[i]};
        bool same=s.species[i]==s.species[j];
        if((s.flags[i]&8)&&!same&&(s.flags[j]&3)==3&&(exact_threats?exact_threats[j]!=0:(uint32_t(s.diet[j])&(1u<<s.shape[i]))!=0)&&d2>.0001f){
            float dist=std::sqrt(d2);
            out.v=out.v-d*((165.f-dist)*1.8f/dist);
            out.flee=true;
        }
        if(!(s.flags[i]&4)||!same||d2>=13225.f)return;
        ++count;center=center+V{s.x[j],s.y[j]};alignment=alignment+V{s.vx[j],s.vy[j]};
        if(d2<1444.f&&d2>.0001f){float dist=std::sqrt(d2);repel=repel-d*((38.f-dist)/dist);}
    };
    if(indices){
        for(int k=0;k<count_indices;++k){int j=indices[k];if(j<0||j>=s.n)return {};float dx=s.x[j]-s.x[i],dy=s.y[j]-s.y[i];visit(j,dx*dx+dy*dy);}
    }
    int j=indices?s.n:0;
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
// Packed rows preserve the reference grid's traversal order. Each entry
// encodes (candidate slot << 1) | authorized directed threat.
// This is a read-only computation; the authoritative ecology decides threats.
inline bool decode_exact_row(const Snapshot &s,const int32_t *entries,int count,
                             std::array<int,capacity> &indices,std::array<uint8_t,capacity> &threats){
    if(!s.valid_size()||count<0||count>s.n||(count>0&&!entries))return false;
    std::array<bool,capacity> seen{};
    threats.fill(0);
    for(int k=0;k<count;++k){
        int code=entries[k];
        if(code<0)return false;
        int j=code>>1;
        if(j>=s.n||seen[j])return false;
        seen[j]=true;indices[k]=j;threats[j]=uint8_t(code&1);
    }
    return true;
}
// Double precision is required: biological ages can be billions of seconds.
// Stage codes: juvenile=0, adult=1, elder=2, subadult=3 (growth only).
struct AgeStep {double age,companion;int stage,previous_growth,growth;bool old;};
inline int growth_phase(double age,double maturity,double lifespan){
    return age>=lifespan*.8?2:age>=maturity?1:age>=maturity*.5?3:0;
}
inline AgeStep advance_age(double age,double companion,double maturity,double lifespan,double dt){
    double next=age+dt;
    return {next,std::min(1e12,companion+1.0),next<maturity?0:next>=lifespan*.8?2:1,
            growth_phase(age,maturity,lifespan),growth_phase(next,maturity,lifespan),next>=lifespan};
}
// A single resource claim is authoritative only in the script transaction;
// the native pool mirrors sequential consumption and never creates food.
struct FoodIndex {
    static constexpr int capacity_food=food_capacity_ceiling;
    int n=0;
    std::vector<V> pos;
    std::vector<int> kind,order;
    std::vector<uint8_t> used;
    FoodIndex(){ensure(initial_food_capacity);}
    bool ensure(int count){
        if(count<0||count>capacity_food)return false;
        if(size_t(count)<=pos.size())return true;
        const int target=scale_bucket(count,initial_food_capacity,capacity_food);
        pos.reserve(target);kind.reserve(target);order.reserve(target);used.reserve(target);
        pos.resize(target);kind.resize(target);order.resize(target);used.resize(target);
        return true;
    }
    void rebuild(int count){
        n=0;
        if(!ensure(count))return;
        for(int i=0;i<count;++i)if(!std::isfinite(pos[i].x)||!std::isfinite(pos[i].y)||kind[i]<0||kind[i]>=5)return;
        n=count;
        for(int i=0;i<n;++i)order[i]=i;
        std::sort(order.begin(),order.begin()+n,[&](int a,int b){
            return pos[a].x<pos[b].x||(pos[a].x==pos[b].x&&a<b);
        });
    }
    int nearest(V p,int mask,bool indexed)const{
        if(n<0||n>capacity_food||size_t(n)>pos.size()||size_t(n)>kind.size()||size_t(n)>used.size()||size_t(n)>order.size()||!std::isfinite(p.x)||!std::isfinite(p.y))return -1;
        float best=67600.f;int chosen=-1;
        auto visit=[&](int i){
            if(i<0||i>=n||kind[i]<0||kind[i]>=5||used[i]||!(mask&(1<<kind[i])))return;
            float dx=pos[i].x-p.x,dy=pos[i].y-p.y,d=dx*dx+dy*dy;
            if(d<best||(chosen>=0&&d==best&&i<chosen)){best=d;chosen=i;}
        };
        if(indexed){
            const double low=double(p.x)-261.0,high=double(p.x)+261.0;
            auto begin=std::lower_bound(order.begin(),order.begin()+n,low,[&](int i,double x){return double(pos[i].x)<x;});
            auto end=std::upper_bound(begin,order.begin()+n,high,[&](double x,int i){return x<double(pos[i].x);});
            for(auto it=begin;it!=end;++it)visit(*it);
        }else for(int i=0;i<n;++i)visit(i);
        return chosen;
    }
    void consume(int i){if(i>=0&&i<n&&size_t(i)<used.size())used[i]=true;}
    size_t allocated_bytes()const{
        return pos.capacity()*sizeof(V)+(kind.capacity()+order.capacity())*sizeof(int)+used.capacity()*sizeof(uint8_t);
    }
};
// Immutable per-batch broad phase. Keep original slot order for floating-point
// accumulation; dense neighborhoods retain the existing SIMD full scan.
struct NeighborIndex {
    std::vector<int> order;
    void rebuild(const Snapshot &s){
        order.clear();
        if(!s.valid_size())return;
        order.reserve(scale_bucket(s.n,initial_capacity,capacity));
        order.resize(s.n);
        for(int i=0;i<s.n;++i)order[i]=i;
        std::sort(order.begin(),order.begin()+s.n,[&](int a,int b){
            return s.x[a]<s.x[b]||(s.x[a]==s.x[b]&&a<b);
        });
    }
    Steering solve(const Snapshot &s,int i)const{
        if(!s.valid_size()||i<0||i>=s.n||order.size()!=size_t(s.n)||!(s.flags[i]&16))return {};
        // Widen the broad phase by one unit to avoid float-rounding edge exclusions.
        const double lo=double(s.x[i])-166.0,hi=double(s.x[i])+166.0;
        auto begin=std::lower_bound(order.begin(),order.begin()+s.n,lo,[&](int j,double x){return double(s.x[j])<x;});
        auto end=std::upper_bound(begin,order.begin()+s.n,hi,[&](double x,int j){return x<double(s.x[j]);});
        if(end-begin>s.n/2)return neighbors(s,i);
        std::array<int,capacity> candidates{};
        int n=0;
        for(auto p=begin;p!=end;++p)if(std::abs(double(s.y[*p])-double(s.y[i]))<=166.0)candidates[n++]=*p;
        std::sort(candidates.begin(),candidates.begin()+n);
        return neighbors(s,i,false,candidates.data(),n);
    }
};
}
