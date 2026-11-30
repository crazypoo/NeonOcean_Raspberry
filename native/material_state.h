#pragma once
#include <array>
#include <algorithm>
#include <cmath>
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
}
