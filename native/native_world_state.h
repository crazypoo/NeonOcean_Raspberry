#pragma once
#include "resident_state.h"
#include "stock_state.h"
#include "vital_state.h"
#include "identity_transactions.h"
#include "water_state.h"
#include <array>
#include <cstdint>
#include <limits>
namespace neon {
struct EnvironmentState {
    using Row=std::array<double,6>; // oxygen, quality, temperature, salinity, aeration, light
    Row values{};
    bool ready=false;
    static bool valid(int field,double value){
        constexpr Row lo{0,0,-2,0,0,0},hi{100,100,40,45,1,1};
        return field>=0&&field<6&&std::isfinite(value)&&value>=lo[field]&&value<=hi[field];
    }
    bool sync(const double *row,int count){
        if(count!=6)return false;
        for(int i=0;i<6;++i)if(!valid(i,row[i]))return false;
        std::copy_n(row,6,values.begin());ready=true;return true;
    }
    double commit(int field,double expected,double value){
        if(!ready||!valid(field,value)||values[field]!=expected)return std::numeric_limits<double>::quiet_NaN();
        values[field]=value;return value;
    }
};
// Non-destructive, bounded last-change stamps. Consumers own independent cursors.
// This is coalesced invalidation, not a durable event stream.
struct WorldJournal {
    enum Domain { Environment, Stock, Water, Material, Age, Graph, Domains };
    using Masks=std::array<uint32_t,Domains>;
    static constexpr Masks full{0x3f,0x3f,0xfffff,0x1ffff,0x1f,0xffff};
    int64_t revision=0;
    std::array<std::array<int64_t,32>,Domains> fields{};
    void mark(const Masks &masks){
        bool changed=false;for(auto m:masks)changed|=m!=0;
        if(!changed||revision==std::numeric_limits<int64_t>::max())return;
        ++revision;
        for(int d=0;d<Domains;++d)for(int b=0;b<32;++b)if(masks[d]&(uint32_t(1)<<b))fields[d][b]=revision;
    }
    void mark(Domain d,uint32_t mask){Masks m{};m[d]=mask;mark(m);}
    bool since(int64_t cursor,Masks &out)const{
        if(cursor< -1||cursor>revision)return false;
        out={};if(cursor==-1){out=full;return true;}
        for(int d=0;d<Domains;++d)for(int b=0;b<32;++b)if(fields[d][b]>cursor)out[d]|=uint32_t(1)<<b;
        return true;
    }
};
struct NativeWorldState {
    // A mutable world owner must not be copied between contexts. Detached
    // validated restore candidates transfer ownership explicitly by move.
    NativeWorldState()=default;
    NativeWorldState(const NativeWorldState&)=delete;
    NativeWorldState& operator=(const NativeWorldState&)=delete;
    NativeWorldState(NativeWorldState&&)=default;
    NativeWorldState& operator=(NativeWorldState&&)=default;
    ResidentState ages;
    StockState stocks;
    IdentityTransactions identities;
    VitalState vitals;
    MaterialState material;
    WaterState water;
    EnvironmentState environment;
    WorldJournal journal;
    // A short-lived write fence for small fixed-size pools, not a periodic
    // publication baseline. No entity copies. All changes share one revision.
    struct NumericFence {
        NativeWorldState &world;
        EnvironmentState env;
        StockState stocks;
        WaterState water;
        MaterialState ledger;
        explicit NumericFence(NativeWorldState &w):world(w),env(w.environment),stocks(w.stocks),water(w.water),ledger(w.material){}
        NumericFence(const NumericFence&)=delete;
        template<size_t N> static uint32_t mask(const std::array<double,N> &a,const std::array<double,N> &b){
            uint32_t out=0;for(size_t i=0;i<N;++i)if(a[i]!=b[i])out|=uint32_t(1)<<i;return out;
        }
        ~NumericFence(){
            WorldJournal::Masks m{};
            m[WorldJournal::Environment]=env.ready!=world.environment.ready?WorldJournal::full[WorldJournal::Environment]:mask(env.values,world.environment.values);
            m[WorldJournal::Stock]=stocks.ready!=world.stocks.ready?WorldJournal::full[WorldJournal::Stock]:mask(stocks.values,world.stocks.values);
            m[WorldJournal::Material]=ledger.ready!=world.material.ready?WorldJournal::full[WorldJournal::Material]:mask(ledger.values,world.material.values);
            m[WorldJournal::Water]=water.ready!=world.water.ready?WorldJournal::full[WorldJournal::Water]:
                (uint32_t(water.total!=world.water.total)|(uint32_t(water.count!=world.water.count)<<1)|(mask(water.mass,world.water.mass)<<2)|(mask(water.fraction,world.water.fraction)<<10)|(uint32_t(water.spatial!=world.water.spatial)<<18)|
                 (uint32_t(water.boundary_direction!=world.water.boundary_direction||water.boundary_budget!=world.water.boundary_budget)<<19));
            world.journal.mark(m);
        }
    };
};
}
