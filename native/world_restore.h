#pragma once
#include "native_world_state.h"
namespace neon {
// One validated restore candidate; callers provide the canonical saved rows.
// Runtime revision tokens are never restored from disk.
struct WorldRestoreInput {
    const std::string *ids=nullptr;
    const double *vital=nullptr,*age=nullptr;
    const int32_t *layout=nullptr;
    int count=0,width=14;
    std::array<double,6> stocks{},environment{};
    std::array<double,17> material{};
    double nutrients=0;
    const double *water=nullptr,*water_spatial=nullptr;
    int layers=0;
    int boundary_direction=-2,boundary_count=0;
    const double *boundary_budget=nullptr;
};
inline bool restore_numeric_world(NativeWorldState &world,const WorldRestoreInput &in){
    if(in.count<0||in.count>capacity||(in.width!=10&&in.width!=14)||in.layers<0||in.layers>WaterState::limit)return false;
    if((in.count&&(!in.ids||!in.vital||!in.age))||(in.layers&&!in.water))return false;
    NativeWorldState next;
    // Preserve monotonic local tokens across adoption of a different world.
    next.ages.revision=world.ages.revision;
    next.vitals.mutation_revision=world.vitals.mutation_revision;
    next.vitals.dirty_revision=world.vitals.dirty_revision;
    next.journal.revision=world.journal.revision;
    const int64_t age_revision=in.layout?next.ages.restore(in.ids,in.age,in.layout,in.count):next.ages.sync(in.ids,in.age,in.count);
    if(age_revision<0||!next.vitals.sync(in.ids,in.vital,in.count,in.width)||!next.identities.sync_members(in.ids,in.count)||
       !next.stocks.sync(in.stocks.data(),6)||!next.environment.sync(in.environment.data(),6)||
       !next.material.sync(in.material.data(),17)||!next.water.sync(in.nutrients,in.water,in.layers))return false;
    if(in.water_spatial&&!next.water.restore_spatial(in.water_spatial,in.layers*WaterState::columns))return false;
    if(!next.water.restore_boundary(in.boundary_direction,in.boundary_budget,in.boundary_count))return false;
    next.journal.mark(WorldJournal::full);
    world=std::move(next);return true;
}
}
