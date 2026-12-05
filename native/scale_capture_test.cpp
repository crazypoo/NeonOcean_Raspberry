#include "lifecycle_world.h"
#include <cassert>
#include <cmath>
int main(){
    using namespace neon;
    // The native death's retained physical mass is the only budget.
    auto split=split_directed_carcass(13.5,20,6.5,0);
    assert(split.directed==6.5&&split.ordinary==7);
    split=split_directed_carcass(20,20,0,94);
    assert(split.directed==13&&split.ordinary==7);
    split=split_directed_carcass(20,20,0,95);
    assert(split.directed==0&&split.ordinary==20);
    split=split_directed_carcass(5,20,0,95);
    assert(split.directed==5&&split.ordinary==0);
    split=split_directed_carcass(0.0009,20,0,0);
    assert(split.directed==0&&split.ordinary==0.0009);
    // One target-local strike charges all real local actors or none.
    {
        const std::string prey="00000000-0000-4000-8000-000000000001",
            local="00000000-0000-4000-8000-000000000002",
            guard="00000000-0000-4000-8000-000000000003",
            remote="00000000-0000-4000-8000-000000000004";
        VitalState v;std::string ids[]={prey,local,guard};
        double rows[]={20,50,10,50,100,80,10,50,100,75,10,50};
        assert(v.sync(ids,rows,3));
        CaptureStrikeReceipt receipt;
        std::vector<CaptureStrikeActor> r={{remote,12,0}},h={{local,2,80}},g={{guard,.25,75}};
        auto bad=g;bad[0].energy=74;
        assert(!capture_strike_transaction(v,prey,20,10,r,h,bad,1,receipt));
        assert(v.rows.at(prey).vital[0]==20&&v.rows.at(local).vital[1]==80);
        assert(capture_strike_transaction(v,prey,20,10,r,h,g,1,receipt));
        assert(std::abs(receipt.after-7.4)<1e-9&&receipt.stress==18);
        assert(v.rows.at(local).vital[1]==76&&v.rows.at(guard).vital[1]==70);
        assert(receipt.contributions.size()==2&&receipt.defenses.size()==1);
        assert(receipt.contributions[0].applied_damage_units+receipt.contributions[1].applied_damage_units==12600000);
        assert(receipt.defenses[0].applied_damage_units==4200000);
        assert(!capture_strike_transaction(v,prey,20,10,r,h,g,1,receipt));
    }
    // Source payment is staged against exact local vitality, for hunters
    // and guards alike. Invalid opening and replay do not debit energy.
    {
        const std::string id="00000000-0000-4000-8000-000000000001";
        VitalState v;double values[]={90,80,10,50};
        assert(v.sync(&id,values,1));double closing=-1;
        assert(!cooperative_source_transaction(v,id,89,80,closing));
        assert(!cooperative_source_transaction(v,id,90,79,closing));
        assert(v.rows.at(id).vital[1]==80);
        assert(cooperative_source_transaction(v,id,90,80,closing)&&closing==75);
        assert(v.rows.at(id).vital[0]==90&&v.rows.at(id).vital[1]==75);
        assert(!cooperative_source_transaction(v,id,90,80,closing));
    }
    // Counter staging rejects stale opening, caps damage and never heals.
    {
        const std::string id="00000000-0000-4000-8000-000000000001";
        VitalState v;double values[]={90,50,10,50};
        assert(v.sync(&id,values,1));double closing=-1;
        assert(!cooperative_counter_transaction(v,id,89,8400000,closing));
        assert(v.rows.at(id).vital[0]==90);
        assert(cooperative_counter_transaction(v,id,90,8400000,closing)&&closing==86);
        assert(!cooperative_counter_transaction(v,id,90,8400000,closing));
        assert(v.commit(id,0,86,3,43,0)==43);
        assert(cooperative_counter_transaction(v,id,43,8400000,closing)&&closing==43);
    }
    // Remote guards contribute only measured prevention. Counter damage
    // is committed on a local attacker; no remote resident is fabricated.
    {
        const std::string prey="00000000-0000-4000-8000-000000000001",
            local="00000000-0000-4000-8000-000000000002",
            remote="00000000-0000-4000-8000-000000000003",
            guard1="00000000-0000-4000-8000-000000000004",
            guard2="00000000-0000-4000-8000-000000000005";
        VitalState v;std::string ids[]={prey,local};
        double rows[]={30,50,10,50,90,80,10,50};
        assert(v.sync(ids,rows,2));
        CaptureStrikeReceipt receipt;
        std::vector<CaptureStrikeActor> r={{remote,12,0}},h={{local,2,80}},
            g={{guard1,.25,0},{guard2,.25,0}};
        assert(!capture_strike_transaction(v,prey,30,10,r,h,{},1,receipt,g,remote));
        auto bad=g;bad[1].subject=remote;
        assert(!capture_strike_transaction(v,prey,30,10,r,h,{},1,receipt,bad,local));
        assert(v.rows.at(prey).vital[0]==30&&v.rows.at(local).vital[1]==80);
        assert(capture_strike_transaction(v,prey,30,10,r,h,{},1,receipt,g,local));
        assert(std::abs(receipt.after-21.6)<1e-9&&receipt.defenses.size()==2);
        assert(receipt.defenses[0].applied_damage_units+receipt.defenses[1].applied_damage_units==8400000);
        assert(receipt.counter_subject==local&&receipt.counter_before==90&&receipt.counter_after==86);
        assert(v.rows.size()==2&&v.rows.at(local).vital[0]==86&&v.rows.at(local).vital[1]==76);
    }
    // Three independent owners, two remote subjects, real numeric death.
    {
        const std::string prey="00000000-0000-4000-8000-000000000001",
            local="00000000-0000-4000-8000-000000000002",
            remote_a="00000000-0000-4000-8000-000000000003",
            remote_b="00000000-0000-4000-8000-000000000004";
        auto h=[](char c){return std::string(64,c);};
        CooperativeCapture plan{h('a'),h('b'),
            {{h('c'),h('d'),remote_a,h('e'),h('1')},{h('f'),h('2'),remote_b,h('3'),h('4')}},
            {{local,5000000},{remote_a,3000000},{remote_b,2000000}}};
        VitalState v;MaterialState m;IdentityTransactions identity;WaterState w;StockState stocks;
        std::string ids[]={prey,local};double rows[20]{};
        rows[1]=50;rows[3]=50;rows[9]=20;
        rows[10]=100;rows[11]=50;rows[13]=50;rows[19]=10;
        double opening[17]{};
        assert(v.sync(ids,rows,2,10)&&identity.sync_members(ids,2)&&m.sync(opening,17)&&w.sync(12,nullptr,0));
        VitalState::Physiology p{},l{};assert(v.phys_read(prey,p)&&v.phys_read(local,l));
        std::vector<CaptureDonor> donors={{local,l,2,.75}};
        auto original=m.values;CaptureReceipt receipt;
        auto invalid=plan;invalid.remote[1].share_id=invalid.remote[0].share_id;
        assert(!capture_death_transaction(v,m,identity,w,stocks,prey,p,original,donors,-1,0,6.5,true,0,12,-1,-1,receipt,0,&invalid));
        assert(v.rows.size()==2&&m.values==original);
        assert(capture_death_transaction(v,m,identity,w,stocks,prey,p,original,donors,-1,0,6.5,true,0,12,-1,-1,receipt,0,&plan));
        assert(v.rows.size()==1&&receipt.remote_shares.size()==2);
        assert(receipt.remote_shares[0].units==3900000&&receipt.remote_shares[1].units==2600000);
        assert(std::abs(receipt.captured-6.5)<1e-9&&std::abs(receipt.ordinary_carcass-7.0)<1e-9);
        assert(std::abs(receipt.death.retained-receipt.ordinary_carcass-6.5)<1e-9);
        assert(!capture_death_transaction(v,m,identity,w,stocks,prey,p,m.values,donors,-1,0,6.5,true,0,w.total,-1,-1,receipt,0,&plan));
        std::map<std::string,uint64_t> entitlement;
        assert(capture_cooperative_budget(plan,prey,donors,20,entitlement));
        std::vector<NutritionShare> shares;double ordinary=0;
        assert(capture_remote_shares(plan,entitlement,13.5,95,shares,ordinary));
        assert(shares[0].units==0&&shares[1].units==0&&ordinary==13.5);
        assert(capture_remote_shares(plan,entitlement,2,94,shares,ordinary));
        assert(shares[0].units==1200000&&shares[1].units==800000&&ordinary==0);
    }
    for(bool proxy:{false,true})for(bool environment:{false,true}){
        VitalState v;MaterialState m;IdentityTransactions identity;WaterState w;StockState stocks;
        std::string ids[]={"prey","p1","p2"};
        double rows[30]{};
        // Health/energy/stress/satiety then six physiology values.
        for(int i=0;i<3;++i){rows[10*i]=i?100:0;rows[10*i+1]=50;rows[10*i+3]=50;}
        rows[9]=proxy?0:20;rows[8]=1;rows[7]=2;rows[6]=4;
        rows[18]=24;rows[19]=10;rows[29]=10;
        double opening[17]{},stock_open[]={30,30,30,30,30,30};
        assert(v.sync(ids,rows,3,10)&&identity.sync_members(ids,3)&&m.sync(opening,17)&&stocks.sync(stock_open,6)&&w.sync(12,nullptr,0));
        VitalState::Physiology prey{},p1{},p2{};assert(v.phys_read("prey",prey)&&v.phys_read("p1",p1)&&v.phys_read("p2",p2));
        std::vector<CaptureDonor> donors={{"p1",p1,2,0.75},{"p2",p2,2,0.75}};
        CaptureReceipt receipt;const auto old=m.values;
        // Refuse an alive prey, stale donor, and duplicate donor without mutation.
        assert(v.commit("prey",0,0,3,1,0)==1);
        assert(!capture_death_transaction(v,m,identity,w,stocks,"prey",prey,old,donors,proxy?2:-1,30,13,environment,0,12,-1,-1,receipt));
        assert(v.commit("prey",0,1,3,0,0)==0);
        auto invalid=donors;invalid[1].id="p1";
        assert(!capture_death_transaction(v,m,identity,w,stocks,"prey",prey,old,invalid,proxy?2:-1,30,13,environment,0,12,-1,-1,receipt));
        assert(v.rows.size()==3&&identity.members.size()==3&&m.values==old&&stocks.values[2]==30&&w.total==12);
        assert(capture_death_transaction(v,m,identity,w,stocks,"prey",prey,old,donors,proxy?2:-1,30,13,environment,0,12,-1,-1,receipt));
        assert(v.rows.size()==2&&!identity.members.count("prey")&&receipt.predators.size()==2);
        assert(std::abs(receipt.consumed-13)<1e-9&&std::abs(receipt.captured-(proxy?0:13))<1e-9);
        assert(receipt.nutrition.size()==2);
        double measured_total=0;
        for(size_t i=0;i<receipt.nutrition.size();++i){
            const auto &n=receipt.nutrition[i];
            const auto &old_phys=donors[i].opening;
            assert(std::abs(n.consumed-n.assimilated-n.gut-n.overflow)<1e-9);
            assert(std::abs(receipt.predators[i][3]-old_phys[3]-n.assimilated)<1e-9);
            assert(std::abs(receipt.predators[i][4]-old_phys[4]-n.gut)<1e-9);
            measured_total+=n.consumed;
        }
        assert(std::abs(measured_total-receipt.consumed)<1e-9);
        assert(std::abs(receipt.death.amount-((proxy?0:7)+3))<1e-9);
        assert(stocks.values[2]==(proxy?17:30));
        const auto closed=m.values;const auto stock_closed=stocks.values;const auto water_closed=w.total;
        assert(!capture_death_transaction(v,m,identity,w,stocks,"prey",prey,closed,donors,proxy?2:-1,stocks.values[2],13,environment,0,w.total,-1,-1,receipt));
        assert(m.values==closed&&stocks.values==stock_closed&&w.total==water_closed);
    }
    // A remote hunter is not inserted in the local vital/identity stores.
    // One local donor receives half of the existing 65% edible fraction.
    {
        VitalState v;MaterialState m;IdentityTransactions identity;WaterState w;StockState stocks;
        std::string ids[]={"prey","local"};
        double rows[20]{};
        rows[1]=50;rows[3]=50;rows[9]=20;
        rows[10]=100;rows[11]=50;rows[13]=50;rows[19]=10;
        double opening[17]{};
        assert(v.sync(ids,rows,2,10)&&identity.sync_members(ids,2)&&m.sync(opening,17)&&w.sync(12,nullptr,0));
        VitalState::Physiology prey{},local{};
        assert(v.phys_read("prey",prey)&&v.phys_read("local",local));
        std::vector<CaptureDonor> donors={{"local",local,2,0.75}};
        CaptureReceipt receipt;const auto before=m.values;
        assert(!capture_death_transaction(v,m,identity,w,stocks,"prey",prey,before,donors,-1,0,13,true,0,12,-1,-1,receipt,1));
        assert(!capture_death_transaction(v,m,identity,w,stocks,"prey",prey,before,donors,-1,0,6.5,true,0,12,-1,-1,receipt,2));
        assert(v.rows.size()==2&&m.values==before);
        assert(capture_death_transaction(v,m,identity,w,stocks,"prey",prey,before,donors,-1,0,6.5,true,0,12,-1,-1,receipt,1));
        assert(std::abs(receipt.captured-6.5)<1e-9&&std::abs(receipt.death.amount-13.5)<1e-9);
        assert(v.rows.size()==1&&identity.members.size()==1&&v.rows.count("local"));
        assert(!capture_death_transaction(v,m,identity,w,stocks,"prey",prey,m.values,donors,-1,0,6.5,true,0,w.total,-1,-1,receipt,1));
    }
}
