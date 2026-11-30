#pragma once
#include <array>
#include <algorithm>
#include <cmath>
#include "vital_state.h"
namespace neon {
// The existing five-pool ledger's cumulative counters. No pool promotion.
struct MaterialState {
    static constexpr int size=17;
    std::array<double,size> values{};
    bool ready=false;
    bool sync(const double *rows,int n){
        if(n!=size)return false;
        for(int i=0;i<n;++i)if(!std::isfinite(rows[i])||rows[i]<0)return false;
        std::copy_n(rows,size,values.begin());ready=true;return true;
    }
    double add(int slot,double expected,double amount){
        if(!ready||slot<0||slot>=size||values[slot]!=expected||!std::isfinite(amount)||amount<0)return -1;
        const double next=values[slot]+amount;
        if(!std::isfinite(next))return -1;
        values[slot]=next;return next;
    }
    void clear(){ready=false;}
};
// One simulation writer: authorize in the rule layer, validate every opening
// before any mutation, then publish both residents and both ledger legs.
inline bool nursing_transfer(VitalState &vitals,MaterialState &material,const std::string &mother,const std::string &calf,const double *opening,double mass,double factor,double *receipt){
    if(mother==calf||!material.ready||!std::isfinite(mass)||mass<=0||!std::isfinite(factor)||factor<=0)return false;
    VitalState::Physiology a{},b{};
    if(!vitals.phys_read(mother,a)||!vitals.phys_read(calf,b))return false;
    if(a[2]!=opening[0]||a[3]!=opening[1]||b[2]!=opening[2]||b[3]!=opening[3]||material.values[2]!=opening[4]||material.values[1]!=opening[5])return false;
    if(a[2]<=0||a[3]<=0||mass>a[3])return false;
    auto next_a=a,next_b=b;
    next_a[2]=std::max(0.0,a[2]-mass*a[2]/a[3]);next_a[3]=a[3]-mass;
    next_b[2]=b[2]+mass*factor;next_b[3]=b[3]+mass;
    const double debit=material.values[2]+mass,credit=material.values[1]+mass;
    if(!VitalState::valid_phys(next_a)||!VitalState::valid_phys(next_b)||!std::isfinite(debit)||!std::isfinite(credit))return false;
    // No callbacks or fallible validation between these writes.
    vitals.rows.at(mother).physiology=next_a;vitals.rows.at(calf).physiology=next_b;
    material.values[2]=debit;material.values[1]=credit;
    receipt[0]=next_a[2];receipt[1]=next_a[3];receipt[2]=next_b[2];receipt[3]=next_b[3];receipt[4]=debit;receipt[5]=credit;
    return true;
}
}
