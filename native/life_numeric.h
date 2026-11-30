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
inline double stock_delta(double opening,double request,double limit,bool add){
    return std::min(add?limit-opening:opening,std::max(0.0,request));
}
}
