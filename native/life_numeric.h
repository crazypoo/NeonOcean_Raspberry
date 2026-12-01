#pragma once
#include "capacity_limits.h"
#include <algorithm>
#include <cmath>
namespace neon {
struct AirStep { double debt, recovery; };
inline AirStep advance_air(double debt,double remaining,double recovery,double demand,double dt,bool dynamic,bool exposed){
    if(dynamic){
        if(exposed){
            if(debt>0.0&&remaining<=0.0)remaining=recovery;
            remaining=std::max(0.0,remaining);
            return {std::max(0.0,debt*(1.0-std::min(1.0,dt/std::max(0.001,remaining)))),std::max(0.0,remaining-dt)};
        }
        return {std::min(600.0,debt+dt*demand),0.0};
    }
    if(exposed){
        if(debt>0.0)remaining=3.0;
        return {0.0,std::max(0.0,remaining-dt)};
    }
    return {std::min(600.0,debt+dt),remaining};
}
struct SocialStep {double familiarity,affinity,rivalry;};
inline SocialStep decay_social(double familiarity,double affinity,double rivalry){
    const double a=std::abs(affinity)<=0.1?0.0:affinity-std::copysign(0.1,affinity);
    return {std::max(0.0,familiarity-0.2),a,std::max(0.0,rivalry-0.25)};
}
inline double advance_remaining(double remaining,double dt){return std::max(0.0,remaining-dt);}
// Flags: resting=1, passive=2, pet=4, stressed action=8,
// combat rest=16, tiring action=32, pet calm action=64.
struct ConditionStep {double stress,energy;bool resting;};
inline ConditionStep advance_condition(double stress,double energy,int flags){
    const bool resting=energy<22.0?true:energy>72.0?false:(flags&1)!=0;
    const double stress_delta=(flags&8)?1.0:(flags&16)?-0.8:-0.35;
    const double energy_delta=(resting||(flags&2)||(flags&16))?0.65:
        (flags&32)?-0.32:((flags&4)&&(flags&64))?0.12:-0.04;
    return {std::clamp(stress+stress_delta,0.0,100.0),std::clamp(energy+energy_delta,0.0,100.0),resting};
}
// Numeric transaction planning. The caller is the sole ecology writer;
// it has already authorized the duel and selected eligible living donors.
struct TerritoryResult {int winner;double energy_a,energy_b,stress_a,stress_b,loser_health;};
inline TerritoryResult territory_duel(double score_a,double score_b,double energy_a,double energy_b,double stress_a,double stress_b,double health_a,double health_b){
    const int winner=score_a>=score_b?0:1;
    const double health=winner==0?health_b:health_a;
    return {winner,std::max(0.0,energy_a-8.0),std::max(0.0,energy_b-8.0),std::min(100.0,stress_a+8.0),std::min(100.0,stress_b+8.0),std::max(std::min(1.0,health),health-5.0)};
}
inline bool birth_funding(const double *rows,int n,double mass,double *debits){
    if(n<0||n>capacity||!std::isfinite(mass)||mass<=0)return false;
    double available=0.0;
    for(int i=0;i<n;++i){
        const double reserve=rows[i*2],tissue=rows[i*2+1];
        if(!std::isfinite(reserve)||!std::isfinite(tissue)||reserve<0||tissue<0)return false;
        available+=reserve+tissue;
    }
    if(!std::isfinite(available)||available+0.000000001<mass)return false;
    double remaining=mass;
    for(int i=0;i<n;++i){
        const double from_reserve=std::min(remaining,rows[i*2]);
        remaining-=from_reserve;
        const double from_body=std::min(remaining,rows[i*2+1]);
        remaining-=from_body;
        debits[i*2]=from_reserve;debits[i*2+1]=from_body;
    }
    return true;
}
inline double recycle_request(double opening,double factor){return opening*0.0015*factor;}
}
