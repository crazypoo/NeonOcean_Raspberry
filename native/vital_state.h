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
    struct Resident {
        Row vital{};
        Row motion{}; // x,y,vx,vy
        bool has_motion=false;
        std::array<double,6> physiology{};
        bool has_physiology=false;
    };
    std::map<std::string,Resident> rows;
    bool ready=false;
    static bool valid(const Row &r){
        for(double x:r)if(!std::isfinite(x)||x<0||x>100)return false;
        return true;
    }
    static bool valid_motion(const Row &r){for(double x:r)if(!std::isfinite(x))return false;return true;}
    using Physiology=std::array<double,6>; // air debt, recovery, digest, reserve, gut, body
    static bool valid_phys(const Physiology &r){
        for(double x:r)if(!std::isfinite(x)||x<0)return false;
        return r[0]<=600.0&&r[2]<=100.00000001&&r[4]<=25.00000001&&r[5]<=10000.00000001;
    }
    bool sync(const std::string *ids,const double *values,int n,int width=4){
        if(n<0||n>100||(width!=4&&width!=8&&width!=10&&width!=14))return false;
        std::map<std::string,Resident> next;
        for(int i=0;i<n;++i){
            Resident r{};std::copy_n(values+i*width,4,r.vital.begin());
            if(width==8||width==14){std::copy_n(values+i*width+4,4,r.motion.begin());r.has_motion=true;}
            if(width==10||width==14){std::copy_n(values+i*width+width-6,6,r.physiology.begin());r.has_physiology=true;}
            if(ids[i].empty()||ids[i].size()>128||!valid(r.vital)||(r.has_motion&&!valid_motion(r.motion))||(r.has_physiology&&!valid_phys(r.physiology))||!next.emplace(ids[i],r).second)return false;
        }
        rows.swap(next);ready=true;return true;
    }
    void clear(){rows.clear();ready=false;}
    bool add(const std::string &id,const Row &row,const Row *motion=nullptr,const Physiology *phys=nullptr){
        if(!ready||rows.size()>=100||id.empty()||id.size()>128||!valid(row)||(motion&&!valid_motion(*motion))||(phys&&!valid_phys(*phys)))return false;
        Resident r{};r.vital=row;if(motion){r.motion=*motion;r.has_motion=true;}if(phys){r.physiology=*phys;r.has_physiology=true;}
        return rows.emplace(id,r).second;
    }
    bool motion_read(const std::string &id,const Row &expected,Row &out)const{
        if(!ready)return false;
        auto it=rows.find(id);
        if(it==rows.end()||!it->second.has_motion||it->second.motion!=expected)return false;
        out=it->second.motion;return true;
    }
    bool motion_commit(const std::string &id,const Row &expected,const Row &next){
        Row opening{};
        if(!motion_read(id,expected,opening)||!valid_motion(next))return false;
        rows.at(id).motion=next;return true;
    }
    // Export from committed rows, never import the presentation read view.
    bool export_rows(const std::string *ids,int n,double *out,int width)const{
        if(!ready||n<0||size_t(n)!=rows.size()||(width!=8&&width!=14))return false;
        for(int i=0;i<n;++i){
            auto it=rows.find(ids[i]);
            if(it==rows.end()||!it->second.has_motion||(width==14&&!it->second.has_physiology))return false;
            for(int j=0;j<i;++j)if(ids[j]==ids[i])return false;
            const auto &r=it->second;
            std::copy(r.motion.begin(),r.motion.end(),out+i*width);
            std::copy(r.vital.begin(),r.vital.end(),out+i*width+4);
            if(width==14)std::copy(r.physiology.begin(),r.physiology.end(),out+i*width+8);
        }
        return true;
    }
    bool phys_read(const std::string &id,Physiology &out)const{
        if(!ready)return false;
        auto it=rows.find(id);
        if(it==rows.end()||!it->second.has_physiology)return false;
        out=it->second.physiology;return true;
    }
    bool phys_commit(const std::string &id,const Physiology &expected,const Physiology &next){
        Physiology current{};
        if(!phys_read(id,current)||current!=expected||!valid_phys(next))return false;
        rows.at(id).physiology=next;return true;
    }
    double phys_set(const std::string &id,int field,double expected,double next){
        Physiology current{};
        if(field<0||field>=6||!phys_read(id,current)||current[field]!=expected)return -1;
        auto updated=current;updated[field]=next;
        return phys_commit(id,current,updated)?next:-1;
    }
    void phys_clear(){for(auto &entry:rows)entry.second.has_physiology=false;}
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
        if(it==rows.end()||it->second.vital[field]!=expected)return -1;
        const double next=transition(it->second.vital[field],op,amount,floor);
        if(next<0||!std::isfinite(next))return -1;
        it->second.vital[field]=next;return next;
    }
};
}
