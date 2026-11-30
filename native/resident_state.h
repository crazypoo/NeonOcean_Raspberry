#pragma once
#include "motion_kernel.h"
#include <string>
#include <limits>
namespace neon {
// Stable runtime slots for the age domain only. Dense caller rows are ordered
// separately. The script still owns durable world transactions and the ledger.
struct ResidentState {
    struct Slot {
        std::string uuid;
        double age=0,companion=0,maturity=0,lifespan=0;
    };
    std::array<Slot,capacity> slots{};
    std::array<int,capacity> order{};
    int count=0;
    int64_t revision=0;
    bool ready=false;
    void invalidate(){
        ready=false;
        if(revision<std::numeric_limits<int64_t>::max())++revision;
    }
    void clear(){
        invalidate();
        for(auto &slot:slots)slot=Slot{};
        count=0;
    }
    int64_t sync(const std::string *ids,const double *rows,int n){
        invalidate();
        if(revision==std::numeric_limits<int64_t>::max()||n<0||n>capacity)return -1;
        for(int i=0;i<n;++i){
            if(ids[i].empty()||ids[i].size()>128)return -1;
            for(int j=0;j<i;++j)if(ids[j]==ids[i])return -1;
            for(int j=0;j<4;++j)if(!std::isfinite(rows[i*4+j])||rows[i*4+j]<0)return -1;
            if(rows[i*4+2]<=0||rows[i*4+3]<=0)return -1;
        }
        std::array<int,capacity> next_order{};
        next_order.fill(-1);
        std::array<bool,capacity> keep{};
        for(int i=0;i<n;++i)for(int j=0;j<capacity;++j)if(slots[j].uuid==ids[i]){
            next_order[i]=j;keep[j]=true;break;
        }
        for(int i=0;i<n;++i)if(next_order[i]<0){
            for(int j=0;j<capacity;++j)if(!keep[j]){
                keep[j]=true;next_order[i]=j;break;
            }
        }
        // All inputs validated and all slots assigned before publication.
        for(int j=0;j<capacity;++j)if(!keep[j])slots[j]=Slot{};
        for(int i=0;i<n;++i){
            slots[next_order[i]]=Slot{ids[i],rows[i*4],rows[i*4+1],rows[i*4+2],rows[i*4+3]};
        }
        order=next_order;count=n;ready=true;
        return revision;
    }
    bool matches(int64_t expected)const{return ready&&expected==revision;}
    bool plan(int64_t expected,double dt,double *out)const{
        if(!matches(expected)||!std::isfinite(dt)||dt<=0)return false;
        for(int i=0;i<count;++i)if(!std::isfinite(slots[order[i]].age+dt))return false;
        for(int i=0;i<count;++i){
            const auto &s=slots[order[i]];
            const auto a=advance_age(s.age,s.companion,s.maturity,s.lifespan,dt);
            out[i*6]=a.age;out[i*6+1]=a.companion;out[i*6+2]=a.stage;
            out[i*6+3]=a.previous_growth;out[i*6+4]=a.growth;out[i*6+5]=a.old?1:0;
        }
        return true;
    }
};
}
