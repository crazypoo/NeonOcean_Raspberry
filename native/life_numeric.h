#pragma once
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
inline double recycle_request(double opening,double factor){return opening*0.0015*factor;}
}
