#pragma once
#include "material_state.h"
namespace neon {
// Internal transaction: validate both domains before touching either.
// Ledger slot names follow the existing formal MaterialLedger.KEYS contract.
inline bool commit_phys_ledger(VitalState &v,MaterialState &m,const std::string &id,
 const VitalState::Physiology &before,const VitalState::Physiology &after,
 const std::array<double,17> &expected,const std::array<double,17> &increments){
    VitalState::Physiology actual{};
    if(!m.ready||!v.phys_read(id,actual)||actual!=before||m.values!=expected||!VitalState::valid_phys(after))return false;
    auto closing=expected;
    for(int i=0;i<17;++i){
        if(!std::isfinite(increments[i])||increments[i]<0)return false;
        closing[i]+=increments[i];
        if(!std::isfinite(closing[i]))return false;
    }
    if(!v.phys_commit(id,before,after))return false;
    m.values=closing;
    return true;
}
struct DigestionReceipt {double portion=0,gain=0,mineral=0;VitalState::Physiology phys{};};
inline bool digest_transaction(VitalState &v,MaterialState &m,const std::string &id,
 const VitalState::Physiology &before,const std::array<double,17> &expected,
 double target,bool environment,DigestionReceipt &receipt){
    if(environment||!std::isfinite(target)||target<0||!VitalState::valid_phys(before))return false;
    const double portion=std::min(before[2],0.25);
    const double used=before[2]>0?before[3]*portion/before[2]:before[3];
    const double gain=std::min(std::max(0.0,target-before[5]),std::max(0.0,used)*0.25);
    const double remaining=used-gain;
    auto after=before;after[2]-=portion;after[3]=std::max(0.0,before[3]-used);after[5]+=gain;
    std::array<double,17> legs{};
    legs[2]=used;legs[9]=environment?remaining*0.8:remaining;
    legs[16]=gain+legs[9];
    // Preserve the two original addition roundings for externalOutput.
    auto mid=expected;mid[16]+=gain;
    if(!std::isfinite(mid[16])||!std::isfinite(mid[16]+legs[9]))return false;
    // The environmental mineral destination is handled by the subsequent
    // mineral transaction, so do not claim a complete environmental commit.
    if(!commit_phys_ledger(v,m,id,before,after,expected,legs))return false;
    m.values[16]=mid[16]+legs[9];
    receipt={portion,gain,environment?remaining*0.2:0.0,after};return true;
}
inline bool drain_transaction(VitalState &v,MaterialState &m,const std::string &id,
 const VitalState::Physiology &before,const std::array<double,17> &expected,bool removed){
    auto after=before;after[2]=after[3]=after[4]=0;
    std::array<double,17> legs{};legs[2]=before[3];legs[5]=before[4];
    if(removed)legs[12]=legs[16]=before[3]+before[4];
    return commit_phys_ledger(v,m,id,before,after,expected,legs);
}
}
