#pragma once
#include "capacity_limits.h"
#include <map>
#include <set>
#include <string>
namespace neon {
// Runtime identity/territory writers. Script owns biological authorization
// and ordered durable side effects (lineage, ledger, event history).
struct IdentityTransactions {
    std::set<std::string> members;
    std::map<std::string,std::string> owners;
    bool members_ready=false,owners_ready=false;
    static bool valid_id(const std::string &id){return !id.empty()&&id.size()<=128;}
    bool sync_members(const std::string *ids,int n){
        if(n<0||n>capacity)return false;
        std::set<std::string> next;
        for(int i=0;i<n;++i)if(!valid_id(ids[i])||!next.insert(ids[i]).second)return false;
        members.swap(next);members_ready=true;return true;
    }
    bool member_commit(const std::string &id,bool add){
        if(!members_ready||!valid_id(id))return false;
        if(add){if(members.size()>=capacity)return false;return members.insert(id).second;}
        return members.erase(id)==1;
    }
    bool sync_owners(const std::string *sites,const std::string *opening,int n){
        if(n<0||n>64)return false;
        std::map<std::string,std::string> next;
        for(int i=0;i<n;++i){
            if(!valid_id(sites[i])||opening[i].size()>128||!next.emplace(sites[i],opening[i]).second)return false;
        }
        owners.swap(next);owners_ready=true;return true;
    }
    bool owner_commit(const std::string &site,const std::string &expected,const std::string &desired){
        if(!owners_ready||desired.size()>128)return false;
        auto it=owners.find(site);
        if(it==owners.end()||it->second!=expected)return false;
        it->second=desired;return true;
    }
    void clear_members(){members.clear();members_ready=false;}
    void clear_owners(){owners.clear();owners_ready=false;}
};
}
