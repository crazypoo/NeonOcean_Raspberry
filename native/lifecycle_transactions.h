#pragma once
#include "capacity_limits.h"
#include "material_transactions.h"
#include "identity_transactions.h"
namespace neon {
// Lifecycle is infrequent: stage bounded candidates and publish once.
// Lineage, events and carcass placement remain rule-layer responsibilities.
inline bool birth_register_transaction(VitalState &v,MaterialState &m,IdentityTransactions &identity,
 const std::string &child,const VitalState::Row &condition,const VitalState::Row *motion,
 const VitalState::Physiology &phys,const std::string *donors,int n,const double *opening,
 const std::array<double,17> &expected,double mass,double *receipt){
    if(!identity.members_ready||!v.ready||!m.ready||m.values!=expected||n<0||n>capacity||
        !std::isfinite(mass)||mass<0||v.rows.size()!=identity.members.size())return false;
    for(const auto &entry:v.rows)if(!identity.members.count(entry.first))return false;
    auto next_v=v;auto next_m=m;auto next_i=identity;
    if(!next_i.member_commit(child,true)||!next_v.add(child,condition,motion,&phys))return false;
    if(mass>0&&!fund_birth_transaction(next_v,next_m,donors,n,opening,expected,mass,receipt))return false;
    if(mass==0){
        if(n!=0)return false;
    }
    v=std::move(next_v);m=next_m;identity=std::move(next_i);
    return true;
}
inline bool death_remove_transaction(VitalState &v,MaterialState &m,IdentityTransactions &identity,
 const std::string &id,const VitalState::Physiology &before,const std::array<double,17> &expected,
 double body,bool removed){
    if(!identity.members_ready||!v.ready||!m.ready||m.values!=expected||
        !std::isfinite(body)||body<0||body>before[5]||v.rows.size()!=identity.members.size())return false;
    for(const auto &entry:v.rows)if(!identity.members.count(entry.first))return false;
    auto next_v=v;auto next_m=m;auto next_i=identity;
    if(!removed){
        next_m.values[13]+=body;next_m.values[15]+=body;
        if(!std::isfinite(next_m.values[13])||!std::isfinite(next_m.values[15]))return false;
    }
    auto ledger_open=next_m.values;
    if(!drain_transaction(next_v,next_m,id,before,ledger_open,removed)||
       !next_v.remove(id)||!next_i.member_commit(id,false))return false;
    v=std::move(next_v);m=next_m;identity=std::move(next_i);
    return true;
}
}
