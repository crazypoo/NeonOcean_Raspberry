#pragma once
#include "motion_kernel.h"
#include <string>
#include <limits>
#include <vector>
#include <cstdint>
#include <unordered_map>
#include <unordered_set>
namespace neon {
// Stable runtime slots for the age domain only. Dense caller rows are ordered
// separately. The script still owns durable world transactions and the ledger.
struct ResidentState {
    struct Slot {
        std::string uuid;
        double age=0,companion=0,maturity=0,lifespan=0;
        std::array<int64_t,4> stamps{};
        int64_t generation=0;
    };
    struct Handle {int slot=-1;int64_t generation=0;};
    std::vector<Slot> slots=std::vector<Slot>(initial_capacity);
    std::vector<int> order=std::vector<int>(initial_capacity);
    Handle handle(int dense)const{
        if(!ready||dense<0||dense>=count)return {};
        const int slot=order[dense];return {slot,slots[slot].generation};
    }
    bool valid_handle(Handle h)const{
        return ready&&h.slot>=0&&size_t(h.slot)<slots.size()&&!slots[h.slot].uuid.empty()&&slots[h.slot].generation==h.generation;
    }
    bool preallocate(int requested){
        const int target=scale_bucket(requested,initial_capacity,capacity);
        if(target<0)return false;
        slots.reserve(target);order.reserve(target);dirty_slots.reserve(target);
        return true;
    }
    size_t allocated_bytes()const{
        return slots.capacity()*sizeof(Slot)+(order.capacity()+dirty_slots.capacity())*sizeof(int);
    }
    int count=0;
    int64_t revision=0,baseline_revision=0;
    bool ready=false;
    std::vector<int> dirty_slots=std::vector<int>(initial_capacity);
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
        std::unordered_set<std::string> incoming;incoming.reserve(n);
        for(int i=0;i<n;++i){
            if(ids[i].empty()||ids[i].size()>128||!incoming.insert(ids[i]).second)return -1;
            for(int j=0;j<4;++j)if(!std::isfinite(rows[i*4+j])||rows[i*4+j]<0)return -1;
            if(rows[i*4+2]<=0||rows[i*4+3]<=0)return -1;
        }
        const int allocated=std::max(int(slots.size()),scale_bucket(n,initial_capacity,capacity));
        if(!preallocate(allocated))return -1;
        slots.resize(allocated);dirty_slots.resize(allocated);
        std::vector<int> next_order(allocated,-1);
        std::vector<uint8_t> keep(allocated,0);
        std::unordered_map<std::string,int> previous;previous.reserve(count);
        for(int j=0;j<allocated;++j)if(!slots[j].uuid.empty())previous.emplace(slots[j].uuid,j);
        for(int i=0;i<n;++i){
            auto it=previous.find(ids[i]);
            if(it!=previous.end()){next_order[i]=it->second;keep[it->second]=true;}
        }
        int free_slot=0;
        for(int i=0;i<n;++i)if(next_order[i]<0){
            while(free_slot<allocated&&keep[free_slot])++free_slot;
            if(free_slot>=allocated)return -1;
            keep[free_slot]=true;next_order[i]=free_slot++;
        }
        // All inputs validated and all slots assigned before publication.
        for(int j=0;j<allocated;++j)if(!keep[j])slots[j]=Slot{};
        for(int i=0;i<n;++i){
            auto &s=slots[next_order[i]];
            const int64_t generation=s.uuid==ids[i]?s.generation:revision;
            s=Slot{ids[i],rows[i*4],rows[i*4+1],rows[i*4+2],rows[i*4+3],{},generation};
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
        int allocated=std::max(initial_capacity,n);
        for(int i=0;i<n;++i){
            if(layout[i]<0||layout[i]>=capacity)return -1;
            allocated=std::max(allocated,int(layout[i])+1);
        }
        allocated=scale_bucket(allocated,initial_capacity,capacity);
        std::vector<uint8_t> seen(allocated,0);
        std::vector<Slot> restored(allocated);
        for(int i=0;i<n;++i){
            const int slot=layout[i];
            if(slot<0||slot>=capacity||seen[slot])return -1;
            seen[slot]=true;restored[slot]=next.slots[next.order[i]];
        }
        if(revision>=std::numeric_limits<int64_t>::max()-1)return -1;
        invalidate();
        slots=std::move(restored);count=n;
        order.resize(allocated);dirty_slots.resize(allocated);
        for(int i=0;i<n;++i){order[i]=layout[i];slots[layout[i]].generation=revision;}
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
        std::vector<double> next(size_t(n)*4);
        std::vector<uint8_t> consumed(changes,0);
        std::unordered_map<std::string,int> edits,previous;
        edits.reserve(changes);previous.reserve(count);
        for(int j=0;j<changes;++j)if(!edits.emplace(edited[j],j).second)return -1;
        for(int j=0;j<count;++j)previous.emplace(slots[order[j]].uuid,order[j]);
        for(int i=0;i<n;++i){
            auto e=edits.find(ids[i]),o=previous.find(ids[i]);
            int edit=e==edits.end()?-1:e->second,old=o==previous.end()?-1:o->second;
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
