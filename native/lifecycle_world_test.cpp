#include "lifecycle_world.h"
#include <cassert>
int main(){
    using namespace neon;
    const std::string ids[]={"parent","child"};
    const double rows[]={100,90,0,82,0,0,10,4,2,40,100,90,0,82,0,0,1,1,0,5};
    const double initial[17]{};const double layers[]={4,.5,8,.5};
    VitalState v;MaterialState m;IdentityTransactions i;WaterState w;
    assert(v.sync(ids,rows,2,10)&&m.sync(initial,17)&&i.sync_members(ids,2)&&w.sync(12,layers,2));
    VitalState::Physiology opening{};assert(v.phys_read("parent",opening));
    auto counters=m.values;DeathWorldReceipt r;
    assert(!death_world_transaction(v,m,i,w,"parent",opening,counters,40,false,true,96,11,1,r));
    assert(v.rows.size()==2&&i.members.size()==2&&m.values==counters&&w.total==12);
    assert(death_world_transaction(v,m,i,w,"parent",opening,counters,40,false,true,95,12,1,r));
    assert(r.amount==46&&r.retained==25&&r.overflow==21);
    assert(m.values[2]==4&&m.values[5]==2&&m.values[13]==40&&m.values[15]==40&&m.values[7]==21);
    assert(std::abs(w.total-(12+21*WaterState::scale))<1e-12);
    assert(!v.rows.count("parent")&&!i.members.count("parent"));
    assert(!death_world_transaction(v,m,i,w,"parent",opening,m.values,40,false,true,95,w.total,1,r));
    assert(v.phys_read("child",opening));
    assert(!death_world_transaction(v,m,i,w,"child",opening,m.values,0,true,true,0,w.total-1,1,r));
    assert(v.rows.count("child")&&i.members.count("child"));
    assert(death_world_transaction(v,m,i,w,"child",opening,m.values,0,true,false,0,w.total,1,r));
    assert(r.amount==5&&r.retained==0&&r.overflow==0&&v.rows.empty()&&i.members.empty());
}
