#pragma once
#include "stock_state.h"
#include "water_state.h"
namespace neon {
// Existing six virtual stocks, dissolved nutrients and formal five-pool
// accounting. No change in ecological rates or scientific boundary.
struct ResourceCycleReceipt {
    std::array<double,6> removed{},added{};
    double grown=0,recycled=0;
};
inline bool resource_cycle(StockState &stock,WaterState &water,MaterialState &ledger,
 const std::array<double,6> &stock_open,double nutrient_open,const std::array<double,17> &ledger_open,
 double irradiance,double fertility,double primary,double food,double recycle,bool deep,
 int upper,int lower,ResourceCycleReceipt &receipt){
    if(!stock.ready||!water.ready||!ledger.ready||stock.values!=stock_open||water.total!=nutrient_open||ledger.values!=ledger_open)return false;
    for(double x:{irradiance,fertility,primary,food,recycle})if(!std::isfinite(x)||x<0)return false;
    if(irradiance>1||fertility>1)return false;
    auto s=stock;auto w=water;auto m=ledger;ResourceCycleReceipt r;
    bool valid=true;
    auto mutate=[&](int slot,double amount,bool add){
        double out[2]{};
        if(!s.commit(slot,s.values[slot],amount,add,out)){valid=false;return 0.0;}
        (add?r.added:r.removed)[slot]+=out[0];return out[0];
    };
    auto transfer=[&](double amount,int layer,bool deposit){
        if(!std::isfinite(amount)){valid=false;return 0.0;}
        if(deposit&&amount<=0)return 0.0;
        double actual=0;
        if(!w.transfer(m,w.total,layer,std::max(0.0,amount),deposit,false,m.values.data(),actual))valid=false;
        return actual;
    };
    auto forage=[&](int slot,double demand){
        const double amount=s.values[slot];
        return mutate(slot,demand*amount/(amount+100.0),false);
    };
    constexpr int phyto=0,zoo=1,krill=2,weed=3,fish=4,benthos=5;
    constexpr double limit=StockState::limit;
    const double phyto_need=std::min(limit-s.values[phyto],s.values[phyto]*0.15*irradiance*fertility*primary*(1.0-s.values[phyto]/limit));
    r.grown=mutate(phyto,transfer(phyto_need,upper,false),true);
    const double weed_need=std::min(limit-s.values[weed],s.values[weed]*0.045*irradiance*fertility*primary*(1.0-s.values[weed]/limit));
    r.grown+=mutate(weed,transfer(weed_need,upper,false),true);
    const double grazing=forage(phyto,s.values[zoo]*0.055*food*(1.0-s.values[zoo]/limit));
    transfer(grazing-mutate(zoo,grazing*0.55,true),lower,true);
    const double krill_food=forage(phyto,s.values[krill]*0.055*food*(1.0-s.values[krill]/limit));
    transfer(krill_food-mutate(krill,krill_food*0.55,true),lower,true);
    double fish_food=forage(zoo,s.values[fish]*0.035*food*(1.0-s.values[fish]/limit));
    fish_food+=forage(krill,s.values[fish]*0.025*food*(1.0-s.values[fish]/limit));
    transfer(fish_food-mutate(fish,fish_food*0.45,true),lower,true);
    const double benthic_food=forage(weed,s.values[benthos]*0.055*food*(1.0-s.values[benthos]/limit));
    transfer(benthic_food-mutate(benthos,benthic_food*0.5,true),lower,true);
    if(deep){
        const double deep_food=forage(benthos,s.values[fish]*0.025*food);
        transfer(deep_food-mutate(fish,deep_food*0.45,true),lower,true);
        const double suspended=forage(benthos,s.values[zoo]*0.02*food);
        transfer(suspended-mutate(zoo,suspended*0.45,true),lower,true);
    }
    for(int i=0;i<6;++i){
        const double loss=mutate(i,s.values[i]*0.0015*recycle,false);
        transfer(loss,lower,true);r.recycled+=loss;
    }
    if(!valid)return false;
    stock=s;water=w;ledger=m;receipt=r;return true;
}
}
