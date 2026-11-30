#pragma once
#include <algorithm>
#include <array>
#include <cmath>
namespace neon {
// One simulation writer. A successful commit returns the exact applied
// amount and closing balance for the formal material-ledger consumer.
struct StockState {
    static constexpr int size=6;
    static constexpr double limit=1000.0;
    std::array<double,size> values{};
    bool ready=false;
    bool sync(const double *opening,int n){
        if(n!=size)return false;
        for(int i=0;i<size;++i)if(!std::isfinite(opening[i])||opening[i]<0||opening[i]>limit)return false;
        std::copy(opening,opening+size,values.begin());
        ready=true;return true;
    }
    bool commit(int index,double expected,double amount,bool add,double *out){
        if(!ready||index<0||index>=size||!std::isfinite(expected)||!std::isfinite(amount)||values[index]!=expected)return false;
        double delta=std::min(add?limit-expected:expected,std::max(0.0,amount));
        double closing=add?expected+delta:expected-delta;
        if(!std::isfinite(closing)||closing<0||closing>limit)return false;
        values[index]=closing;out[0]=delta;out[1]=closing;return true;
    }
    void clear(){ready=false;}
};
}
