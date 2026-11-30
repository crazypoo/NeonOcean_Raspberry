#pragma once
#include "lifecycle_transactions.h"
#include "water_state.h"
namespace neon {
struct DeathWorldReceipt { double amount=0,retained=0,overflow=0; };
// The caller has authorized the death. Stage all numerical destinations,
// including carcass overflow, before removing the resident.
inline bool death_world_transaction(VitalState &v,MaterialState &m,IdentityTransactions &identity,WaterState &water,
 const std::string &id,const VitalState::Physiology &before,const std::array<double,17> &expected,
 double body,bool pet,bool environment,int detritus_count,double nutrients,int layer,DeathWorldReceipt &receipt){
    if(detritus_count<0||detritus_count>96||(environment&&(!water.ready||water.total!=nutrients)))return false;
    auto nv=v;auto nm=m;auto ni=identity;auto nw=water;
    if(!death_remove_transaction(nv,nm,ni,id,before,expected,body,pet))return false;
    DeathWorldReceipt r;
    r.amount=pet?5.0:body+before[3]+before[4];
    if(!std::isfinite(r.amount)||r.amount<0)return false;
    if(r.amount>0){
        if(!environment){if(!pet)nm.values[16]+=r.amount;}
        else {
            if(pet)nm.values[15]+=r.amount;
            r.retained=detritus_count<96?std::min(25.0,r.amount):0.0;
            r.overflow=r.amount-r.retained;
            if(r.overflow>0){double accepted=0;
                if(!nw.transfer(nm,nutrients,layer,r.overflow,true,false,nm.values.data(),accepted))return false;
            }
        }
    }
    for(double x:nm.values)if(!std::isfinite(x)||x<0)return false;
    v=std::move(nv);m=nm;identity=std::move(ni);water=nw;receipt=r;return true;
}
}
