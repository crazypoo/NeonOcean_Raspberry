#pragma once
#include "motion_kernel.h"
#include <string>
#include <limits>
#include <vector>
#include <cstdint>
namespace neon {
// Stable runtime slots for the age domain only. Dense caller rows are ordered
// separately. The script still owns durable world transactions and the ledger.
struct ResidentState {
    struct Slot {
        std::string uuid;
        double age=0,companion=0,maturity=0,lifespan=0;
        std::array<int64_t,4> stamps{};
    };
    std::array<Slot,capacity> slots{};
    std::array<int,capacity> order{};
    int count=0;
    int64_t revision=0,baseline_revision=0;
    bool ready=false;
    std::array<int,capacity> dirty_slots{};
    int dirty_count=0;
    int64_t dirty_base=-1;
    void invalidate(){
        ready=false;dirty_count=0;dirty_base=-1;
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
        order=next_order;count=n;ready=true;baseline_revision=revision;
        for(int i=0;i<count;++i)slots[order[i]].stamps.fill(revision);
        return revision;
    }
    // Checkpoint import preserves slot assignment, but creates a fresh local
    // revision: serialized revisions are never usable as live write tokens.
    int64_t restore(const std::string *ids,const double *rows,const int32_t *layout,int n){
        if(n<0||n>capacity)return -1;
        ResidentState next;
        if(next.sync(ids,rows,n)<0)return -1;
        std::array<bool,capacity> seen{};
        std::array<Slot,capacity> restored{};
        for(int i=0;i<n;++i){
            const int slot=layout[i];
            if(slot<0||slot>=capacity||seen[slot])return -1;
            seen[slot]=true;restored[slot]=next.slots[next.order[i]];
        }
        if(revision>=std::numeric_limits<int64_t>::max()-1)return -1;
        invalidate();
        slots=restored;count=n;
        for(int i=0;i<n;++i)order[i]=layout[i];
        ready=true;baseline_revision=revision;
        for(int i=0;i<count;++i)slots[order[i]].stamps.fill(revision);
        return revision;
    }
    // Atomic age-domain write: validate/plan all residents before mutation.
    // Delta is tied to precisely one base/result revision. Membership changes
    // require a fresh full checkpoint (sync invalidates this delta).
    int64_t advance(int64_t expected,double dt,double *out){
        if(revision>=std::numeric_limits<int64_t>::max()-1||!plan(expected,dt,out))return -1;
        dirty_count=0;dirty_base=expected;
        for(int i=0;i<count;++i){
            auto &s=slots[order[i]];
            if(s.age!=out[i*6]||s.companion!=out[i*6+1])dirty_slots[dirty_count++]=order[i];
            if(s.age!=out[i*6])s.stamps[0]=revision+1;
            if(s.companion!=out[i*6+1])s.stamps[1]=revision+1;
            s.age=out[i*6];s.companion=out[i*6+1];
        }
        return ++revision;
    }
    // Reorder/membership/profile edits only. Unchanged resident rows stay native.
    int64_t reconcile(int64_t expected,const std::string *ids,int n,const std::string *edited,const double *values,int changes){
        if(!matches(expected)||n<0||n>capacity||changes<0||changes>n)return -1;
        std::array<double,capacity*4> next{};
        std::array<bool,capacity> consumed{};
        for(int i=0;i<n;++i){
            int edit=-1,old=-1;
            for(int j=0;j<changes;++j)if(edited[j]==ids[i]){if(edit>=0)return -1;edit=j;}
            for(int j=0;j<count;++j)if(slots[order[j]].uuid==ids[i]){old=order[j];break;}
            if(edit>=0){if(consumed[edit])return -1;consumed[edit]=true;std::copy_n(values+edit*4,4,next.begin()+i*4);}
            else if(old>=0){const auto &s=slots[old];next[i*4]=s.age;next[i*4+1]=s.companion;next[i*4+2]=s.maturity;next[i*4+3]=s.lifespan;}
            else return -1;
        }
        for(int j=0;j<changes;++j)if(!consumed[j])return -1;
        ResidentState candidate=*this;
        auto version=candidate.sync(ids,next.data(),n);
        if(version<0)return -1;
        *this=std::move(candidate);return version;
    }
    // Membership/profile reconciliation uses a fresh baseline; ordinary age
    // advancement has individual field stamps for independent readers.
    struct AgeChanges {
        int64_t revision=0;bool reset=false;
        std::vector<std::string> ids;std::vector<int32_t> masks;std::vector<double> values;
    };
    bool changes_since(int64_t cursor,AgeChanges &out)const{
        if(cursor< -1||cursor>revision)return false;
        AgeChanges next;next.revision=revision;next.reset=cursor<baseline_revision||cursor==-1||!ready;
        if(ready)for(int i=0;i<count;++i){
            const auto &r=slots[order[i]];uint32_t mask=next.reset?15u:0u;
            if(!next.reset)for(int b=0;b<4;++b)if(r.stamps[b]>cursor)mask|=1u<<b;
            if(!mask)continue;
            next.ids.push_back(r.uuid);next.masks.push_back(int32_t(mask));
            next.values.insert(next.values.end(),{r.age,r.companion,r.maturity,r.lifespan});
        }
        out=std::move(next);return true;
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
