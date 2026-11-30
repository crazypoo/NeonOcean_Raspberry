#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <string>
namespace neon {
// The four living-condition fields have one native write owner.
// A script dictionary retains the synchronous compatibility read view.
// No per-tick import: initialize only at birth or validated world adoption.
struct VitalState {
    using Row=std::array<double,4>; // health, energy, stress, satiety
    std::map<std::string,Row> rows;
    bool ready=false;
    static bool valid(const Row &r){
        for(double x:r)if(!std::isfinite(x)||x<0||x>100)return false;
        return true;
    }
    bool sync(const std::string *ids,const double *values,int n){
        if(n<0||n>100)return false;
        std::map<std::string,Row> next;
        for(int i=0;i<n;++i){
            Row r{};std::copy_n(values+i*4,4,r.begin());
            if(ids[i].empty()||ids[i].size()>128||!valid(r)||!next.emplace(ids[i],r).second)return false;
        }
        rows.swap(next);ready=true;return true;
    }
    void clear(){rows.clear();ready=false;}
    bool add(const std::string &id,const Row &row){
        if(!ready||rows.size()>=100||id.empty()||id.size()>128||!valid(row))return false;
        return rows.emplace(id,row).second;
    }
    bool remove(const std::string &id){return ready&&rows.erase(id)==1;}
    // op 0: signed adjustment; op 1: injury with non-healing floor;
    // op 2: protection minimum; op 3: explicit validated replacement.
    static double transition(double before,int op,double amount,double floor){
        if(!std::isfinite(before)||before<0||before>100||!std::isfinite(amount)||!std::isfinite(floor))return -1;
        switch(op){
            case 0:return std::clamp(before+amount,0.0,100.0);
            case 1:return amount>=0&&floor>=0&&floor<=100?std::max(std::min(before,floor),before-amount):-1;
            case 2:return amount>=0&&amount<=100?std::max(before,amount):-1;
            case 3:return amount>=0&&amount<=100?amount:-1;
            default:return -1;
        }
    }
    double commit(const std::string &id,int field,double expected,int op,double amount,double floor){
        if(!ready||field<0||field>=4)return -1;
        auto it=rows.find(id);
        if(it==rows.end()||it->second[field]!=expected)return -1;
        const double next=transition(it->second[field],op,amount,floor);
        if(next<0||!std::isfinite(next))return -1;
        it->second[field]=next;return next;
    }
};
}
