#pragma once
#include "lifecycle_transactions.h"
#include "water_state.h"
#include "stock_state.h"
namespace neon {
struct DeathWorldReceipt { double amount=0,retained=0,overflow=0; };
// Split only material actually retained by the existing atomic death transaction.
// The directed claim is rounded down; all residual material stays local.
// With only one particle slot, do not over-credit the remote hunter.
struct DirectedCarcassSplit { double directed=0,ordinary=0; };
inline DirectedCarcassSplit split_directed_carcass(double retained,double body,double local_captured,int slots_before){
    DirectedCarcassSplit result{0,retained};
    if(!std::isfinite(retained)||!std::isfinite(body)||!std::isfinite(local_captured)||
       retained<=0||body<0||local_captured<0||slots_before<0||slots_before>=96)return result;
    const double entitlement=std::max(0.0,body*0.65-local_captured);
    const double directed=std::floor(std::min(retained,entitlement)*1000000.0)/1000000.0;
    if(directed<0.001||(slots_before==95&&retained>directed))return result;
    return {directed,retained-directed};
}

// The caller has authorized the death. Stage all numerical destinations,
// including carcass overflow, before removing the resident.
inline bool death_world_transaction(VitalState &v,MaterialState &m,IdentityTransactions &identity,WaterState &water,
 const std::string &id,const VitalState::Physiology &before,const std::array<double,17> &expected,
 double body,bool pet,bool environment,int detritus_count,double nutrients,int layer,DeathWorldReceipt &receipt){
    if(detritus_count<0||detritus_count>96||(environment&&(!water.ready||water.total!=nutrients)))return false;
    auto nv=v;auto nm=m;auto ni=identity;auto nw=water;
    if(!death_remove_transaction(nv,nm,ni,id,before,expected,body,pet))return false;
    DeathWorldReceipt r;
    r.amount=pet?5.0:body+before[3]+before[4];
    if(!std::isfinite(r.amount)||r.amount<0)return false;
    if(r.amount>0){
        if(!environment){if(!pet)nm.values[16]+=r.amount;}
        else {
            if(pet)nm.values[15]+=r.amount;
            r.retained=detritus_count<96?std::min(25.0,r.amount):0.0;
            r.overflow=r.amount-r.retained;
            if(r.overflow>0){double accepted=0;
                if(!nw.transfer(nm,nutrients,layer,r.overflow,true,false,nm.values.data(),accepted))return false;
            }
        }
    }
    for(double x:nm.values)if(!std::isfinite(x)||x<0)return false;
    v=std::move(nv);m=nm;identity=std::move(ni);water=nw;receipt=r;return true;
}

// The prey remains an opening row until all transfers and its removal succeed.
// Caller authorizes encounters and provides the existing diet/mass coefficients.
struct CaptureDonor {
    std::string id;
    VitalState::Physiology opening{};
    double factor=0,efficiency=0;
};
// Numeric core accepts only a caller-verified, measured encounter. A digest
// is a binding, not a signature verifier. The existing V2 journal must
// authenticate each owner action and bind the target's actual strike receipt
// before the graph bridge may pass this input.
struct RemoteParticipant {
    std::string owner,scope,subject,action_digest,share_id;
};
struct ContributionReceipt {
    std::string subject;
    uint64_t applied_damage_units=0;
};
struct DefenseParticipant {
    std::string owner,scope,subject,action_digest,role;
    uint64_t prevented_damage_units=0;
};
struct NutritionShare {
    std::string id,owner,scope,subject;
    uint64_t units=0;
};
struct CooperativeCapture {
    std::string certificate,plan_digest;
    std::vector<RemoteParticipant> remote;
    std::vector<ContributionReceipt> contributions;
};
inline bool capture_hex64(const std::string &s){
    return s.size()==64&&std::all_of(s.begin(),s.end(),[](char c){return (c>='0'&&c<='9')||(c>='a'&&c<='f');});
}
inline bool capture_subject(const std::string &s){
    if(s.size()!=36)return false;
    for(size_t i=0;i<s.size();++i){
        const char c=s[i];
        if(i==8||i==13||i==18||i==23){if(c!='-')return false;}
        else if(!((c>='0'&&c<='9')||(c>='a'&&c<='f')))return false;
    }
    return true;
}
// 1 unit = 1e-6 physical mass, maximum body mass 10000.
// Weights are measured damage in 1e-6 health units (<=100 per strike).
// Bounds keep product and sum within uint64_t; ties use lexical subject.
inline bool capture_apportion(uint64_t total,const std::map<std::string,uint64_t> &weights,
    std::map<std::string,uint64_t> &shares){
    if(total>10000000000ULL||weights.empty()||weights.size()>16)return false;
    uint64_t denominator=0;
    for(const auto &row:weights){
        if(!capture_subject(row.first)||row.second>100000000ULL)return false;
        denominator+=row.second;
    }
    if(!denominator)return false;
    std::map<std::string,uint64_t> result;
    std::vector<std::pair<uint64_t,std::string>> remainders;
    uint64_t assigned=0;
    for(const auto &row:weights){
        const uint64_t product=total*row.second;
        const uint64_t amount=product/denominator;
        result[row.first]=amount;assigned+=amount;
        if(row.second)remainders.emplace_back(product%denominator,row.first);
    }
    std::sort(remainders.begin(),remainders.end(),[](const auto &a,const auto &b){
        return a.first!=b.first?a.first>b.first:a.second<b.second;
    });
    if(total-assigned>remainders.size())return false;
    for(size_t i=0;i<total-assigned;++i)++result[remainders[i].second];
    shares=std::move(result);return true;
}
inline bool capture_cooperative_budget(const CooperativeCapture &plan,const std::string &prey,
    const std::vector<CaptureDonor> &donors,double body,std::map<std::string,uint64_t> &shares){
    if(!capture_hex64(plan.certificate)||!capture_hex64(plan.plan_digest)||plan.remote.empty()||
       plan.remote.size()>15||donors.size()+plan.remote.size()>16||
       !std::isfinite(body)||body<0||body>10000.00000001)return false;
    std::set<std::string> members,share_ids;
    std::map<std::string,std::string> scopes;
    for(const auto &d:donors)if(d.id==prey||!capture_subject(d.id)||!members.insert(d.id).second)return false;
    for(const auto &r:plan.remote){
        if(r.subject==prey||!capture_subject(r.subject)||!members.insert(r.subject).second||
           !capture_hex64(r.owner)||!capture_hex64(r.scope)||!capture_hex64(r.action_digest)||
           !capture_hex64(r.share_id)||!share_ids.insert(r.share_id).second)return false;
        auto prior=scopes.emplace(r.owner,r.scope);
        if(prior.first->second!=r.scope)return false;
    }
    if(scopes.size()>4||plan.contributions.size()!=members.size())return false;
    std::map<std::string,uint64_t> weights;
    uint64_t damage=0;
    for(const auto &r:plan.contributions){
        if(!members.count(r.subject)||r.applied_damage_units>100000000ULL||
           !weights.emplace(r.subject,r.applied_damage_units).second)return false;
        damage+=r.applied_damage_units;
    }
    if(damage>100000000ULL)return false;
    return capture_apportion(uint64_t(std::floor(body*0.65*1000000.0)),weights,shares);
}
// Only actual retained carcass material can fund remote shares. If storage
// cannot fit every directed particle plus the remainder, retain it locally.
// This preserves the original single-remote fail-closed capacity policy.
inline bool capture_remote_shares(const CooperativeCapture &plan,const std::map<std::string,uint64_t> &entitlements,
    double retained,int slots_before,std::vector<NutritionShare> &out,double &ordinary){
    if(!std::isfinite(retained)||retained<0||retained>25||slots_before<0||slots_before>96||
       (slots_before==96&&retained>0))return false;
    uint64_t requested=0;std::map<std::string,uint64_t> remote_weights;
    for(const auto &r:plan.remote){
        auto it=entitlements.find(r.subject);
        if(it==entitlements.end()||!remote_weights.emplace(r.subject,it->second).second||
           it->second>10000000000ULL)return false;
        requested+=it->second;
    }
    const uint64_t available=std::min(requested,uint64_t(std::floor(retained*1000000.0)));
    std::map<std::string,uint64_t> allocated;
    // Proportional reduction using the already rounded entitlements would
    // overflow the generic damage-weight limit. Available <=25e6 and each
    // entitlement <=1e10, so the exact product still fits uint64_t.
    uint64_t assigned=0;
    std::vector<std::pair<uint64_t,std::string>> remainders;
    if(requested){
        for(const auto &r:remote_weights){
            const uint64_t product=available*r.second;
            allocated[r.first]=product/requested;assigned+=allocated[r.first];
            if(r.second)remainders.emplace_back(product%requested,r.first);
        }
        std::sort(remainders.begin(),remainders.end(),[](const auto &a,const auto &b){return a.first!=b.first?a.first>b.first:a.second<b.second;});
        if(available-assigned>remainders.size())return false;
        for(size_t i=0;i<available-assigned;++i)++allocated[remainders[i].second];
    }
    std::vector<NutritionShare> result;
    uint64_t used=0;size_t particles=0;
    for(const auto &r:plan.remote){
        uint64_t units=requested?allocated.at(r.subject):0;
        if(units<1000)units=0;
        result.push_back({r.share_id,r.owner,r.scope,r.subject,units});
        used+=units;if(units)++particles;
    }
    double remainder=retained-double(used)/1000000.0;
    if(remainder<0)return false;
    if(particles+(remainder>0?1:0)>size_t(96-slots_before)){
        for(auto &r:result)r.units=0;
        remainder=retained;
    }
    out=std::move(result);ordinary=remainder;return true;
}

// Target-local strike: all local energy and victim vitality changes are
// staged together. Remote power must be verified by the owner journal.
// Contributions are target-authoritative attribution of actual damage,
// not independently measured physical hits from remote devices.
// Staged owner-local counter. The live world is adopted only after
// its exact SQLite candidate is durably committed.
inline bool cooperative_source_transaction(VitalState &v,const std::string &subject,
    double health,double energy,double &closing){
    if(!capture_subject(subject)||!std::isfinite(health)||health<75||health>100||
       !std::isfinite(energy)||energy<50||energy>100)return false;
    auto row=v.rows.find(subject);
    if(!v.ready||row==v.rows.end()||row->second.vital[0]!=health||row->second.vital[1]!=energy)return false;
    auto next=v;
    const double paid=next.commit(subject,1,energy,0,-5.,0.);
    if(paid!=energy-5.)return false;
    v=std::move(next);closing=paid;return true;
}
inline bool cooperative_counter_transaction(VitalState &v,const std::string &subject,double before,
    uint64_t units,double &closing){
    if(!capture_subject(subject)||!std::isfinite(before)||before<=0||before>100||units>22400000)return false;
    auto next=v;
    const double result=next.commit(subject,0,before,1,std::min(4.,double(units)/2000000.),45.);
    if(result<0)return false;
    v=std::move(next);closing=result;return true;
}
struct CaptureStrikeActor { std::string subject; double power=0,energy=0; };
struct CaptureStrikeReceipt {
    double before=0,after=0,stress=0,unguarded=0,applied=0;
    std::vector<ContributionReceipt> contributions,defenses;
    std::map<std::string,double> energy;
    int64_t local_nutrition_units=-1;
    std::string counter_subject;
    double counter_before=0,counter_after=0;
};
inline bool capture_strike_transaction(VitalState &v,const std::string &target,double health,double stress,
    const std::vector<CaptureStrikeActor> &remote,const std::vector<CaptureStrikeActor> &hunters,
    const std::vector<CaptureStrikeActor> &guards,double scarcity,CaptureStrikeReceipt &receipt,
    const std::vector<CaptureStrikeActor> &remote_guards={},const std::string &counter_target={}){
    if(!v.ready||!capture_subject(target)||remote.empty()||remote.size()+hunters.size()>16||
       hunters.size()>3||guards.size()+remote_guards.size()>3||remote.size()+hunters.size()+remote_guards.size()>16||!std::isfinite(scarcity)||scarcity<.2||scarcity>1||
       !std::isfinite(health)||health<=0||health>100||!std::isfinite(stress)||stress<0||stress>100)return false;
    auto prey=v.rows.find(target);
    if(prey==v.rows.end()||prey->second.vital[0]!=health||prey->second.vital[2]!=stress)return false;
    std::set<std::string> seen{target};
    std::map<std::string,uint64_t> remote_weights,local_weights,guard_weights;
    double remote_power=0;
    for(const auto &r:remote){
        if(!capture_subject(r.subject)||!seen.insert(r.subject).second||v.rows.count(r.subject)||
           !std::isfinite(r.power)||r.power<8||r.power>16)return false;
        remote_power+=r.power;remote_weights[r.subject]=uint64_t(std::llround(r.power*1000000));
    }
    auto next=v;CaptureStrikeReceipt out;
    auto pay=[&](const CaptureStrikeActor &a,double cost){
        auto row=next.rows.find(a.subject);
        if(!capture_subject(a.subject)||!seen.insert(a.subject).second||row==next.rows.end()||
           row->second.vital[0]<=0||!std::isfinite(a.energy)||a.energy<cost||
           row->second.vital[1]!=a.energy)return false;
        double closing=next.commit(a.subject,1,a.energy,0,-cost,0);
        if(closing!=a.energy-cost)return false;
        out.energy[a.subject]=closing;return true;
    };
    for(const auto &a:hunters){
        if(!std::isfinite(a.power)||a.power<=0||a.power>100||!pay(a,4))return false;
        local_weights[a.subject]=std::max<uint64_t>(1,uint64_t(std::llround(a.power*1000000)));
    }
    double reduction=0;
    for(const auto &a:guards){
        if(!std::isfinite(a.power)||a.power<.08||a.power>.30||!pay(a,5))return false;
        reduction+=a.power;guard_weights[a.subject]=uint64_t(std::llround(a.power*1000000));
    }
    // Remote guard cost was paid by its own owner and validated by the
    // V2 action bundle. Never create a remote VitalState row.
    for(const auto &a:remote_guards){
        if(!capture_subject(a.subject)||!seen.insert(a.subject).second||v.rows.count(a.subject)||
           !std::isfinite(a.power)||a.power<.08||a.power>.30)return false;
        reduction+=a.power;guard_weights[a.subject]=uint64_t(std::llround(a.power*1000000));
    }
    if(!counter_target.empty()&&(remote_guards.empty()||!local_weights.count(counter_target)))return false;
    const double base=std::min(16.0,remote_power)*scarcity;
    out.before=health;out.unguarded=base*(hunters.empty()?1.0:1.4);
    out.applied=out.unguarded*(1-std::min(.65,reduction));
    out.after=next.commit(target,0,health,1,out.applied,0);
    out.stress=next.commit(target,2,stress,0,8,0);
    if(out.after<0||out.after>=health||out.stress<0)return false;
    const uint64_t actual=uint64_t(std::llround((health-out.after)*1000000));
    const uint64_t local_units=hunters.empty()?0:(actual*2+3)/7;
    std::map<std::string,uint64_t> assigned,local;
    if(!capture_apportion(actual-local_units,remote_weights,assigned)||
       (!hunters.empty()&&!capture_apportion(local_units,local_weights,local)))return false;
    for(const auto &r:assigned)out.contributions.push_back({r.first,r.second});
    for(const auto &r:local)out.contributions.push_back({r.first,r.second});
    if(!guard_weights.empty()){
        const uint64_t prevented=uint64_t(std::llround(std::max(0.0,std::min(health,out.unguarded)-(health-out.after))*1000000));
        std::map<std::string,uint64_t> guarded;
        if(!capture_apportion(prevented,guard_weights,guarded))return false;
        for(const auto &r:guarded)out.defenses.push_back({r.first,r.second});
        if(!counter_target.empty()){
            out.counter_subject=counter_target;
            out.counter_before=next.rows.at(counter_target).vital[0];
            out.counter_after=next.commit(counter_target,0,out.counter_before,1,std::min(4.,double(prevented)/2000000.),45.);
            if(out.counter_after<0)return false;
        }
    }
    if(prey->second.has_physiology){
        std::map<std::string,uint64_t> damage,entitlements;
        for(const auto &r:out.contributions)damage.emplace(r.subject,r.applied_damage_units);
        if(!capture_apportion(uint64_t(std::floor(prey->second.physiology[5]*.65*1000000.0)),damage,entitlements))return false;
        out.local_nutrition_units=0;
        for(const auto &r:hunters)out.local_nutrition_units+=int64_t(entitlements.at(r.subject));
    }
    v=std::move(next);receipt=std::move(out);return true;
}

struct CaptureNutritionReceipt {
    double consumed=0,assimilated=0,gut=0,overflow=0;
};
struct CaptureReceipt {
    std::vector<VitalState::Physiology> predators;
    std::vector<CaptureNutritionReceipt> nutrition;
    std::vector<NutritionShare> remote_shares;
    double ordinary_carcass=0;
    double captured=0,stock_removed=0,consumed=0,gut_overflow=0;
    DeathWorldReceipt death;
};
inline bool capture_death_transaction(VitalState &v,MaterialState &m,IdentityTransactions &identity,
    WaterState &water,StockState &stocks,const std::string &id,const VitalState::Physiology &before,
    const std::array<double,17> &expected,const std::vector<CaptureDonor> &donors,
    int stock_slot,double stock_opening,double requested,bool environment,int detritus_count,
    double nutrients,int carcass_layer,int mineral_layer,CaptureReceipt &receipt,int remote_members=0,
    const CooperativeCapture *cooperative=nullptr){
    if((donors.empty()&&!cooperative)||donors.size()>size_t(release_residents)||!m.ready||m.values!=expected||
       !identity.members_ready||!identity.members.count(id)||!std::isfinite(requested)||requested<0||
       stock_slot< -1||stock_slot>=StockState::size||!VitalState::valid_phys(before)||
       (environment&&(!water.ready||water.total!=nutrients)))return false;
    VitalState::Physiology prey{};
    if(!v.phys_read(id,prey)||prey!=before||v.rows.at(id).vital[0]!=0.0)return false;
    // Remote participants are not native donors. One authenticated remote
    // hunter may leave its share in the actual carcass for organic escrow.
    // The ordinary local and proxy paths retain the original exact contract.
    if(remote_members<0||remote_members>1||(remote_members!=0&&stock_slot>=0))return false;
    std::map<std::string,uint64_t> entitlements;
    double local_requested=0;
    if(cooperative){
        if(remote_members||stock_slot>=0||!environment||
           !capture_cooperative_budget(*cooperative,id,donors,before[5],entitlements))return false;
        for(const auto &r:cooperative->remote)if(identity.members.count(r.subject)||v.rows.count(r.subject))return false;
        uint64_t units=0;
        for(const auto &d:donors)units+=entitlements.at(d.id);
        local_requested=double(units)/1000000.0;
    }else local_requested=before[5]*0.65*double(donors.size())/double(donors.size()+remote_members);
    if(stock_slot<0&&std::abs(requested-local_requested)>1e-8*std::max(1.0,before[5]))return false;
    if(stock_slot>=0&&(!stocks.ready||stocks.values[stock_slot]!=stock_opening||before[5]!=0))return false;
    auto nv=v;auto nm=m;auto ni=identity;auto nw=water;auto ns=stocks;
    CaptureReceipt next;next.predators.reserve(donors.size());next.nutrition.reserve(donors.size());
    std::set<std::string> seen;
    for(const auto &donor:donors){
        if(donor.id==id||!identity.members.count(donor.id)||!seen.insert(donor.id).second||
           !std::isfinite(donor.factor)||donor.factor<=0||!std::isfinite(donor.efficiency)||
           donor.efficiency<0||donor.efficiency>1)return false;
        VitalState::Physiology old{};
        if(!nv.phys_read(donor.id,old)||old!=donor.opening||nv.rows.at(donor.id).vital[0]<=0.0)return false;
        double mass=cooperative?double(entitlements.at(donor.id))/1000000.0:requested/double(donors.size());
        if(stock_slot>=0){
            double transfer[2]{};
            if(!ns.commit(stock_slot,ns.values[stock_slot],mass,false,transfer))return false;
            mass=transfer[0];next.stock_removed+=mass;
        }else{
            next.captured+=mass;nm.values[13]+=mass;nm.values[15]+=mass;
        }
        const double assimilated=std::min(mass*donor.efficiency,std::max(0.0,100-old[2])/donor.factor);
        const double waste=std::max(0.0,mass-assimilated);
        const double accepted=std::min(waste,std::max(0.0,25-old[4]));
        const double overflow=waste-accepted;
        auto after=old;
        after[2]+=assimilated*donor.factor;after[3]+=assimilated;after[4]+=accepted;
        if(!nv.phys_commit(donor.id,old,after))return false;
        nm.values[1]+=assimilated;nm.values[4]+=accepted;
        if(environment&&overflow>0){
            double credited=0;
            if(!nw.transfer(nm,nw.total,mineral_layer,overflow,true,false,nm.values.data(),credited))return false;
        }else if(!environment){nm.values[10]+=overflow;nm.values[16]+=overflow;}
        next.consumed+=mass;next.gut_overflow+=overflow;next.predators.push_back(after);
        next.nutrition.push_back({mass,assimilated,accepted,overflow});
    }
    const double body=std::max(0.0,before[5]-next.captured);
    if(!death_world_transaction(nv,nm,ni,nw,id,before,nm.values,body,false,environment,
        detritus_count,nw.total,carcass_layer,next.death))return false;
    next.ordinary_carcass=next.death.retained;
    if(cooperative&&!capture_remote_shares(*cooperative,entitlements,next.death.retained,detritus_count,
        next.remote_shares,next.ordinary_carcass))return false;
    v=std::move(nv);m=nm;identity=std::move(ni);water=nw;stocks=ns;receipt=std::move(next);
    return true;
}
}
