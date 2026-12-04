#include "world_restore.h"
#include <cassert>
int main(){
    using namespace neon;
    NativeWorldState w;
    const std::string ids[]={"a","b"};
    const double vitals[]={100,90,0,82,1,2,3,4,0,0,10,4,2,40,100,90,0,82,5,6,7,8,0,0,1,1,0,5};
    const double ages[]={20,5,100,1000,40,10,100,1000};
    const int32_t layout[]={9,3};const double layers[]={4,.5,8,.5};
    WorldRestoreInput in;in.ids=ids;in.vital=vitals;in.age=ages;in.layout=layout;in.count=2;
    in.stocks={650,360,300,400,250,220};in.environment={90,95,24,35,.7,.8};in.nutrients=12;in.water=layers;in.layers=2;
    assert(restore_numeric_world(w,in));
    const auto old_age=w.ages.revision,old_vital=w.vitals.mutation_revision,old_world=w.journal.revision;
    assert(w.ages.order[0]==9&&w.ages.order[1]==3&&w.ages.slots[9].age==20);
    assert(w.identities.members.count("b")&&w.vitals.rows.at("a").physiology[5]==40);
    in.stocks[0]=-1;assert(!restore_numeric_world(w,in));
    assert(w.stocks.values[0]==650&&w.ages.revision==old_age&&w.journal.revision==old_world);
    in.stocks[0]=500;in.environment[2]=25;
    const double weights[]={.25,.25,.25,.25,0,0,0,0, .125,.125,.125,.125,.125,.125,.125,.125};
    in.water_spatial=weights;
    assert(restore_numeric_world(w,in));
    assert(w.ages.revision>old_age&&w.vitals.mutation_revision>old_vital&&w.journal.revision>old_world);
    assert(w.stocks.values[0]==500&&w.environment.values[2]==25&&w.water.total==12&&w.water.spatial[0][0]==.25&&w.water.spatial[0][7]==0);
    WorldJournal::Masks changes{};assert(w.journal.since(old_world,changes)&&changes==WorldJournal::full);
    VitalState::DirtyDelta delta;bool reset=false;assert(w.vitals.changes_since(old_vital,delta,reset,14)&&reset&&delta.changed.size()==2);
    double malformed[16]={};in.water_spatial=malformed;auto grid=w.water.spatial;auto grid_token=w.journal.revision;
    assert(!restore_numeric_world(w,in)&&w.water.spatial==grid&&w.journal.revision==grid_token);
    in.water_spatial=weights;
    const double budget[]={0.01,0.02};
    in.boundary_direction=1;in.boundary_count=2;in.boundary_budget=budget;
    assert(restore_numeric_world(w,in)&&w.water.boundary_direction==1&&w.water.boundary_budget[1]==.02);
    auto boundary_token=w.journal.revision;
    {NativeWorldState::NumericFence fence(w);w.water.reset_boundary();}
    assert(w.journal.since(boundary_token,changes)&&changes[WorldJournal::Water]==(1u<<19));
    assert(restore_numeric_world(w,in));
    double invalid_budget[]={0.01,-1};in.boundary_budget=invalid_budget;
    boundary_token=w.journal.revision;
    assert(!restore_numeric_world(w,in)&&w.journal.revision==boundary_token&&w.water.boundary_budget[1]==.02);
    in.boundary_budget=budget;
    in.boundary_direction=-2;in.boundary_count=0;in.boundary_budget=nullptr;
    assert(restore_numeric_world(w,in)&&w.water.boundary_direction==-2);
    int32_t bad[]={9,9};in.layout=bad;auto token=w.journal.revision;
    assert(!restore_numeric_world(w,in)&&w.journal.revision==token&&w.ages.order[1]==3);
}
