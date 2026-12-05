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
