#pragma once
#include "capacity_limits.h"
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <map>
#include <string>
#include <vector>
namespace neon {
// Sole writer is the simulation worker (or main thread at an idle fence).
// Owns the committed numerical publication, NOT the biological decision graph.
struct EntityPublication {
    static constexpr int width=10; // position, velocity, health, energy, stress, satiety, age, companion
    using Row=std::array<double,width>;
    using Table=std::map<std::string,Row>;
    struct Delta {
        int64_t base=-1,revision=-1;
        std::vector<std::string> added,removed,changed;
        std::vector<double> values;
    };
    Table state;
    int64_t revision=0;
    int64_t clear(){
        if(revision==std::numeric_limits<int64_t>::max())return -1;
        state.clear();return ++revision;
    }
    bool commit(int64_t expected,const std::string *ids,const double *rows,int n,Delta &out){
        if(expected!=revision||revision==std::numeric_limits<int64_t>::max()||n<0||n>capacity)return false;
        Table next;
        Delta delta;delta.base=expected;
        for(int i=0;i<n;++i){
            if(ids[i].empty()||ids[i].size()>128||next.count(ids[i]))return false;
            Row row{};
            for(int j=0;j<width;++j){
                const double x=rows[i*width+j];
                if(!std::isfinite(x)||(j>=4&&x<0)||(j>=4&&j<=7&&x>100))return false;
                row[j]=x;
            }
            next.emplace(ids[i],row);
            auto old=state.find(ids[i]);
            if(old==state.end())delta.added.push_back(ids[i]);
            if(old==state.end()||old->second!=row){
                delta.changed.push_back(ids[i]);delta.values.insert(delta.values.end(),row.begin(),row.end());
            }
        }
        for(const auto &entry:state)if(!next.count(entry.first))delta.removed.push_back(entry.first);
        state.swap(next);delta.revision=++revision;out=std::move(delta);return true;
    }
};
}
