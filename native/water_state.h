#pragma once
#include "material_state.h"
namespace neon {
// Dissolved nutrient index and its depth partition are one pool.
struct WaterState {
    static constexpr int limit=8;
    static constexpr double scale=0.014;
    double total=0;
    int count=0;
    bool ready=false;
    std::array<double,limit> mass{},fraction{};
    bool sync(double opening,const double *rows,int n){
        if(!std::isfinite(opening)||opening<0||opening>100||n<0||n>limit)return false;
        std::array<double,limit> values{},parts{};
        double sum=0;
        for(int i=0;i<n;++i){
            const double a=rows[i*2],f=rows[i*2+1];
            if(!std::isfinite(a)||a<0||!std::isfinite(f)||f<=0||f>1)return false;
            values[i]=a;parts[i]=f;sum+=a;
        }
        if(n&&std::abs(sum-opening)>0.0001)return false;
        total=opening;count=n;mass=values;fraction=parts;ready=true;return true;
    }
    bool mix(double rate){
        if(!ready||!std::isfinite(rate))return false;
        auto next=mass;
        for(int i=0;i+1<count;++i){
            double flux=(next[i]/fraction[i]-next[i+1]/fraction[i+1])*std::min(fraction[i],fraction[i+1])*std::clamp(rate,0.0,0.1);
            if(!std::isfinite(flux))return false;
            flux=std::clamp(flux,-next[i+1],next[i]);
            next[i]-=flux;next[i+1]+=flux;
        }
        mass=next;return true;
    }
    bool transfer(MaterialState &ledger,double expected,int index,double requested,bool deposit,bool external,const double *opening,double &applied){
        if(!ready||!ledger.ready||total!=expected||!std::isfinite(requested)||requested<0||index< -1||index>=count||(count>0&&index<0))return false;
        for(int i=0;i<17;++i)if(ledger.values[i]!=opening[i])return false;
        auto next=mass;auto counters=ledger.values;
        double actual=0,closing=total;
        if(deposit){
            actual=std::min(requested,std::max(0.0,100-total)/scale);
            closing=std::min(100.0,total+actual*scale);
            if(index>=0)next[index]+=actual*scale;
            counters[7]+=actual;counters[11]+=requested-actual;counters[16]+=requested-actual;
        }else{
            actual=std::min(requested,total/scale);
            if(index>=0){const double take=std::min(next[index],actual*scale);next[index]-=take;actual=take/scale;}
            closing=std::max(0.0,total-actual*scale);
            counters[8]+=actual;if(external)counters[16]+=actual;
        }
        for(double x:counters)if(!std::isfinite(x)||x<0)return false;
        for(int i=0;i<count;++i)if(!std::isfinite(next[i])||next[i]<0)return false;
        total=closing;mass=next;ledger.values=counters;applied=actual;return true;
    }
};
}
