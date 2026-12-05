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
struct CaptureNutritionReceipt {
    double consumed=0,assimilated=0,gut=0,overflow=0;
};
struct CaptureReceipt {
    std::vector<VitalState::Physiology> predators;
    std::vector<CaptureNutritionReceipt> nutrition;
    double captured=0,stock_removed=0,consumed=0,gut_overflow=0;
    DeathWorldReceipt death;
};
inline bool capture_death_transaction(VitalState &v,MaterialState &m,IdentityTransactions &identity,
    WaterState &water,StockState &stocks,const std::string &id,const VitalState::Physiology &before,
    const std::array<double,17> &expected,const std::vector<CaptureDonor> &donors,
    int stock_slot,double stock_opening,double requested,bool environment,int detritus_count,
    double nutrients,int carcass_layer,int mineral_layer,CaptureReceipt &receipt,int remote_members=0){
    if(donors.empty()||donors.size()>size_t(release_residents)||!m.ready||m.values!=expected||
       !identity.members_ready||!identity.members.count(id)||!std::isfinite(requested)||requested<0||
       stock_slot< -1||stock_slot>=StockState::size||!VitalState::valid_phys(before)||
       (environment&&(!water.ready||water.total!=nutrients)))return false;
    VitalState::Physiology prey{};
    if(!v.phys_read(id,prey)||prey!=before||v.rows.at(id).vital[0]!=0.0)return false;
    // Remote participants are not native donors. One authenticated remote
    // hunter may leave its share in the actual carcass for organic escrow.
    // The ordinary local and proxy paths retain the original exact contract.
    if(remote_members<0||remote_members>1||(remote_members!=0&&stock_slot>=0))return false;
    const double local_requested=before[5]*0.65*double(donors.size())/double(donors.size()+remote_members);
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
        double mass=requested/double(donors.size());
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
    v=std::move(nv);m=nm;identity=std::move(ni);water=nw;stocks=ns;receipt=std::move(next);
    return true;
}
}
