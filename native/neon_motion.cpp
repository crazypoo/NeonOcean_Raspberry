#include "motion_kernel.h"
#include "life_numeric.h"
#include "resident_state.h"
#include "stock_state.h"
#include "entity_publication.h"
#include "identity_transactions.h"
#include "vital_state.h"
#include "material_state.h"
#include "material_transactions.h"
#include "lifecycle_transactions.h"
#include "lifecycle_world.h"
#include <godot_cpp/variant/array.hpp>
#include <godot_cpp/variant/utility_functions.hpp>
#include "water_state.h"
#include "resource_cycle.h"
#include "native_world_state.h"
#include "world_read_scope.h"
#include "shared_motion_profile.h"
#include "world_restore.h"
#include <godot_cpp/variant/packed_int64_array.hpp>
#include <godot_cpp/variant/packed_string_array.hpp>
#include <godot_cpp/variant/dictionary.hpp>
#include <godot_cpp/classes/ref_counted.hpp>
#include <godot_cpp/classes/random_number_generator.hpp>
#include <godot_cpp/core/class_db.hpp>
#include <godot_cpp/godot.hpp>
#include <godot_cpp/variant/packed_int32_array.hpp>
#include <godot_cpp/variant/packed_float64_array.hpp>
#include <godot_cpp/variant/packed_vector2_array.hpp>
#include <godot_cpp/variant/packed_vector3_array.hpp>
#include <godot_cpp/variant/vector4.hpp>
#include <limits>
#include <cstdlib>
using namespace godot;
class NeonMotionKernel : public RefCounted {
    GDCLASS(NeonMotionKernel,RefCounted)
    neon::Snapshot world;
    neon::NativeWorldState state_owner;
    neon::WorldReadScope read_scope;
    bool shared_motion_enabled=false;
    std::vector<std::shared_ptr<const neon::MotionProfile>> motion_profiles;
    Dictionary graph_roots,graph_views,graph_read_cache;
    std::array<int64_t,16> graph_read_stamps{};
    bool graph_fault=false;
    Ref<RandomNumberGenerator> world_rng,life_rng;
    bool graph_ready=false;
    Dictionary auxiliary;
    bool auxiliary_ready=false;
    neon::ResidentState &residents=state_owner.ages;
    neon::StockState &stocks=state_owner.stocks;
    neon::EntityPublication publication;
    neon::IdentityTransactions &identities=state_owner.identities;
    neon::VitalState &vitals=state_owner.vitals;
    neon::MaterialState &material=state_owner.material;
    neon::WaterState &water=state_owner.water;
    neon::NeighborIndex neighbor_index;
    bool indexed_neighbors=true;
    neon::FoodIndex food;
protected:
    static void _bind_methods(){
        ClassDB::bind_method(D_METHOD("prepare_food","positions","kinds","used"),&NeonMotionKernel::prepare_food);
        ClassDB::bind_method(D_METHOD("nearest_food","position","mask"),&NeonMotionKernel::nearest_food);
        ClassDB::bind_method(D_METHOD("consume_food","index"),&NeonMotionKernel::consume_food);
        ClassDB::bind_method(D_METHOD("nearest_prey","index"),&NeonMotionKernel::nearest_prey);
        ClassDB::bind_method(D_METHOD("integrate_compact","position","velocity","desired","current","speed","dt","x_bounds","y_bounds","flags"),&NeonMotionKernel::integrate_compact);
        ClassDB::bind_method(D_METHOD("integrate","position","velocity","desired","current","speed","dt","low","high","flags"),&NeonMotionKernel::integrate);
        ClassDB::bind_method(D_METHOD("set_indexed_neighbors","enabled"),&NeonMotionKernel::set_indexed_neighbors);
        ClassDB::bind_method(D_METHOD("api_version"),&NeonMotionKernel::api_version);
        ClassDB::bind_method(D_METHOD("backend"),&NeonMotionKernel::backend);
        ClassDB::bind_method(D_METHOD("air_transition","debt","remaining","recovery","demand","dt","dynamic","exposed"),&NeonMotionKernel::air_transition);
        ClassDB::bind_method(D_METHOD("social_decay_batch","rows"),&NeonMotionKernel::social_decay_batch);
        ClassDB::bind_method(D_METHOD("territory_transaction","rows"),&NeonMotionKernel::territory_transaction);
        ClassDB::bind_method(D_METHOD("birth_funding_transaction","rows","mass"),&NeonMotionKernel::birth_funding_transaction);
        ClassDB::bind_method(D_METHOD("condition_batch","rows"),&NeonMotionKernel::condition_batch);
        ClassDB::bind_method(D_METHOD("recycling_batch","stocks","factor"),&NeonMotionKernel::recycling_batch);
        ClassDB::bind_method(D_METHOD("remaining_batch","rows","seconds"),&NeonMotionKernel::remaining_batch);
        ClassDB::bind_method(D_METHOD("resident_integrate","id","expected","desired","current","speed","dt","x_bounds","y_bounds","flags"),&NeonMotionKernel::resident_integrate);
        ClassDB::bind_method(D_METHOD("resident_integrate_checked","id","expected","desired","current","speed","dt","x_bounds","y_bounds","flags","blocked"),&NeonMotionKernel::resident_integrate_checked);
        ClassDB::bind_method(D_METHOD("resident_ice","id","expected","limit"),&NeonMotionKernel::resident_ice);
        ClassDB::bind_method(D_METHOD("phys_set","id","field","expected","next"),&NeonMotionKernel::phys_set);
        ClassDB::bind_method(D_METHOD("phys_clear"),&NeonMotionKernel::phys_clear);
        ClassDB::bind_method(D_METHOD("resident_air","id","debt","remaining","recovery","demand","dt","dynamic","exposed"),&NeonMotionKernel::resident_air);
        ClassDB::bind_method(D_METHOD("vitals_sync","ids","rows"),&NeonMotionKernel::vitals_sync);
        ClassDB::bind_method(D_METHOD("vitals_add","id","row"),&NeonMotionKernel::vitals_add);
        ClassDB::bind_method(D_METHOD("vitals_remove","id"),&NeonMotionKernel::vitals_remove);
        ClassDB::bind_method(D_METHOD("vitals_commit","id","field","expected","op","amount","floor"),&NeonMotionKernel::vitals_commit);
        ClassDB::bind_method(D_METHOD("vitals_clear"),&NeonMotionKernel::vitals_clear);
        ClassDB::bind_method(D_METHOD("shared_counter_stage","subject","before","units"),&NeonMotionKernel::shared_counter_stage);
        ClassDB::bind_method(D_METHOD("shared_source_stage","subject","health","energy"),&NeonMotionKernel::shared_source_stage);
        ClassDB::bind_method(D_METHOD("shared_vital_matches","subject","field","expected"),&NeonMotionKernel::shared_vital_matches);
        ClassDB::bind_method(D_METHOD("shared_capture_strike","target","health","stress","remote","hunters","guards","scarcity","remote_guards","counter_target"),&NeonMotionKernel::shared_capture_strike,DEFVAL(Array()),DEFVAL(String()));
        ClassDB::bind_method(D_METHOD("member_sync","ids"),&NeonMotionKernel::member_sync);
        ClassDB::bind_method(D_METHOD("member_commit","id","add"),&NeonMotionKernel::member_commit);
        ClassDB::bind_method(D_METHOD("member_clear"),&NeonMotionKernel::member_clear);
        ClassDB::bind_method(D_METHOD("owner_sync","sites","owners"),&NeonMotionKernel::owner_sync);
        ClassDB::bind_method(D_METHOD("owner_commit","site","expected","desired"),&NeonMotionKernel::owner_commit);
        ClassDB::bind_method(D_METHOD("owner_clear"),&NeonMotionKernel::owner_clear);
        ClassDB::bind_method(D_METHOD("vital_dirty_reset"),&NeonMotionKernel::vital_dirty_reset);
        ClassDB::bind_method(D_METHOD("vital_dirty_collect","revision"),&NeonMotionKernel::vital_dirty_collect);
        ClassDB::bind_method(D_METHOD("entity_reset"),&NeonMotionKernel::entity_reset);
        ClassDB::bind_method(D_METHOD("entity_publish","revision","ids","rows"),&NeonMotionKernel::entity_publish);
        ClassDB::bind_method(D_METHOD("entity_publish_residents","revision","ids","ages"),&NeonMotionKernel::entity_publish_residents);
        ClassDB::bind_method(D_METHOD("resident_numeric_checkpoint","ids"),&NeonMotionKernel::resident_numeric_checkpoint);
        ClassDB::bind_method(D_METHOD("stock_sync","opening"),&NeonMotionKernel::stock_sync);
        ClassDB::bind_method(D_METHOD("stock_commit","slot","expected","amount","add"),&NeonMotionKernel::stock_commit);
        ClassDB::bind_method(D_METHOD("stock_clear"),&NeonMotionKernel::stock_clear);
        ClassDB::bind_method(D_METHOD("resource_cycle_commit","stocks","nutrients","ledger","parameters","layers"),&NeonMotionKernel::resource_cycle_commit);
        ClassDB::bind_method(D_METHOD("environment_sync","values"),&NeonMotionKernel::environment_sync);
        ClassDB::bind_method(D_METHOD("environment_commit","field","expected","value"),&NeonMotionKernel::environment_commit);
        ClassDB::bind_method(D_METHOD("environment_clear"),&NeonMotionKernel::environment_clear);
        ClassDB::bind_method(D_METHOD("environment_checkpoint"),&NeonMotionKernel::environment_checkpoint);
        ClassDB::bind_method(D_METHOD("world_changes","cursor"),&NeonMotionKernel::world_changes);
        ClassDB::bind_method(D_METHOD("world_changes_full","cursor"),&NeonMotionKernel::world_changes_full);
        ClassDB::bind_method(D_METHOD("world_delta","cursor","width"),&NeonMotionKernel::world_delta);
        ClassDB::bind_method(D_METHOD("renew_read_scope"),&NeonMotionKernel::renew_read_scope);
        ClassDB::bind_method(D_METHOD("world_delta_scoped","generation","cursor","width"),&NeonMotionKernel::world_delta_scoped);
        ClassDB::bind_method(D_METHOD("graph_bind","roots","world_rng","life_rng"),&NeonMotionKernel::graph_bind);
        ClassDB::bind_method(D_METHOD("graph_clear"),&NeonMotionKernel::graph_clear);
        ClassDB::bind_method(D_METHOD("graph_mutate","domain","container","operation","key","value"),&NeonMotionKernel::graph_mutate);
        ClassDB::bind_method(D_METHOD("graph_checkpoint"),&NeonMotionKernel::graph_checkpoint);
        ClassDB::bind_method(D_METHOD("graph_active"),&NeonMotionKernel::graph_active);
        ClassDB::bind_method(D_METHOD("graph_faulted"),&NeonMotionKernel::graph_faulted);
        ClassDB::bind_method(D_METHOD("graph_verify"),&NeonMotionKernel::graph_verify);
        ClassDB::bind_method(D_METHOD("graph_verify_roots","roots"),&NeonMotionKernel::graph_verify_roots);
        ClassDB::bind_method(D_METHOD("graph_read","domain"),&NeonMotionKernel::graph_read);
        ClassDB::bind_method(D_METHOD("hereditary_resident","id","species"),&NeonMotionKernel::hereditary_resident);
        ClassDB::bind_method(D_METHOD("hereditary_verify_roster","residents"),&NeonMotionKernel::hereditary_verify_roster);
        ClassDB::bind_method(D_METHOD("vent_initialize_commit","opening","enable","biome"),&NeonMotionKernel::vent_initialize_commit);
        ClassDB::bind_method(D_METHOD("bed_commit","projection","candidate"),&NeonMotionKernel::bed_commit);
        ClassDB::bind_method(D_METHOD("vent_recharge_commit","opening","dt"),&NeonMotionKernel::vent_recharge_commit);
        ClassDB::bind_method(D_METHOD("vent_react_commit","id","opening","phys","ledger","request"),&NeonMotionKernel::vent_react_commit);
        ClassDB::bind_method(D_METHOD("aux_sync","opening"),&NeonMotionKernel::aux_sync);
        ClassDB::bind_method(D_METHOD("aux_commit","key","expected","value"),&NeonMotionKernel::aux_commit);
        ClassDB::bind_method(D_METHOD("aux_checkpoint"),&NeonMotionKernel::aux_checkpoint);
        ClassDB::bind_method(D_METHOD("oxygen_account_commit","expected","delta","reason","opening"),&NeonMotionKernel::oxygen_account_commit);
        ClassDB::bind_method(D_METHOD("world_restore","input","world_rng","life_rng"),&NeonMotionKernel::world_restore);
        ClassDB::bind_method(D_METHOD("world_checkpoint","ids"),&NeonMotionKernel::world_checkpoint);
        ClassDB::bind_method(D_METHOD("water_sync","total","rows"),&NeonMotionKernel::water_sync);
        ClassDB::bind_method(D_METHOD("water_mix","rate"),&NeonMotionKernel::water_mix);
        ClassDB::bind_method(D_METHOD("water_advect","velocity","dt"),&NeonMotionKernel::water_advect);
        ClassDB::bind_method(D_METHOD("water_advect_2d","vx","vy","dt"),&NeonMotionKernel::water_advect_2d);
        ClassDB::bind_method(D_METHOD("water_spatial"),&NeonMotionKernel::water_spatial);
        ClassDB::bind_method(D_METHOD("water_boundary_checkpoint"),&NeonMotionKernel::water_boundary_checkpoint);
        ClassDB::bind_method(D_METHOD("water_boundary_restore","budget"),&NeonMotionKernel::water_boundary_restore);
        ClassDB::bind_method(D_METHOD("water_advect_shared","vx","vy","dt"),&NeonMotionKernel::water_advect_shared);
        ClassDB::bind_method(D_METHOD("water_sync_spatial","total","rows","weights"),&NeonMotionKernel::water_sync_spatial);
        ClassDB::bind_method(D_METHOD("water_transfer","expected","layer","amount","deposit","external","ledger"),&NeonMotionKernel::water_transfer);
        ClassDB::bind_method(D_METHOD("material_sync","rows"),&NeonMotionKernel::material_sync);
        ClassDB::bind_method(D_METHOD("digest_water_commit","id","opening","ledger","target","nutrients","layer"),&NeonMotionKernel::digest_water_commit);
        ClassDB::bind_method(D_METHOD("birth_graph_commit","child","child_row","ids","opening","ledger","mass","graph"),&NeonMotionKernel::birth_graph_commit);
        ClassDB::bind_method(D_METHOD("death_graph_commit","id","opening","ledger","body","pet","graph"),&NeonMotionKernel::death_graph_commit);
        ClassDB::bind_method(D_METHOD("birth_register_commit","child","child_row","ids","opening","ledger","mass"),&NeonMotionKernel::birth_register_commit);
        ClassDB::bind_method(D_METHOD("death_remove_commit","id","opening","ledger","body","removed"),&NeonMotionKernel::death_remove_commit);
        ClassDB::bind_method(D_METHOD("fund_birth_commit","ids","opening","ledger","mass"),&NeonMotionKernel::fund_birth_commit);
        ClassDB::bind_method(D_METHOD("digest_commit","id","opening","ledger","target"),&NeonMotionKernel::digest_commit);
        ClassDB::bind_method(D_METHOD("drain_commit","id","opening","ledger","removed"),&NeonMotionKernel::drain_commit);
        ClassDB::bind_method(D_METHOD("nursing_commit","mother","calf","opening","mass","factor"),&NeonMotionKernel::nursing_commit);
        ClassDB::bind_method(D_METHOD("material_add","slot","expected","amount"),&NeonMotionKernel::material_add);
        ClassDB::bind_method(D_METHOD("material_clear"),&NeonMotionKernel::material_clear);
        ClassDB::bind_method(D_METHOD("material_checkpoint"),&NeonMotionKernel::material_checkpoint);
        ClassDB::bind_method(D_METHOD("resident_reconcile","revision","ids","edited","rows"),&NeonMotionKernel::resident_reconcile);
        ClassDB::bind_method(D_METHOD("resident_sync","ids","rows"),&NeonMotionKernel::resident_sync);
        ClassDB::bind_method(D_METHOD("resident_age_plan","revision","seconds"),&NeonMotionKernel::resident_age_plan);
        ClassDB::bind_method(D_METHOD("resident_checkpoint","revision"),&NeonMotionKernel::resident_checkpoint);
        ClassDB::bind_method(D_METHOD("resident_advance","revision","seconds"),&NeonMotionKernel::resident_advance);
        ClassDB::bind_method(D_METHOD("resident_delta","base","revision"),&NeonMotionKernel::resident_delta);
        ClassDB::bind_method(D_METHOD("resident_restore","schema","ids","rows","slots"),&NeonMotionKernel::resident_restore);
        ClassDB::bind_method(D_METHOD("resident_clear"),&NeonMotionKernel::resident_clear);
        ClassDB::bind_method(D_METHOD("scale_kernel_capacity"),&NeonMotionKernel::scale_kernel_capacity);
        ClassDB::bind_method(D_METHOD("scale_memory_profile"),&NeonMotionKernel::scale_memory_profile);
        ClassDB::bind_method(D_METHOD("scale_preallocate","residents","food"),&NeonMotionKernel::scale_preallocate);
        ClassDB::bind_method(D_METHOD("scale_atomic_predation"),&NeonMotionKernel::scale_atomic_predation);
        ClassDB::bind_method(D_METHOD("scale_reserve","domain","row","previous"),&NeonMotionKernel::scale_reserve);
        ClassDB::bind_method(D_METHOD("age_batch","rows","biological_seconds"),&NeonMotionKernel::age_batch);
        ClassDB::bind_method(D_METHOD("desired_batch","shapes","speeds","phases","dirs","now"),&NeonMotionKernel::desired_batch);
        ClassDB::bind_method(D_METHOD("set_shared_motion_profiles","enabled"),&NeonMotionKernel::set_shared_motion_profiles);
        ClassDB::bind_method(D_METHOD("neighbor_exact_batch","positions","velocities","shapes","species","flags","previous","offsets","entries"),&NeonMotionKernel::neighbor_exact_batch);
        ClassDB::bind_method(D_METHOD("neighbor_batch","positions","velocities","shapes","species","diets","flags","previous"),&NeonMotionKernel::neighbor_batch);
    }
public:
    int api_version()const{return 3;}
    int scale_kernel_capacity()const{return neon::capacity;}
    bool scale_atomic_predation()const{return true;}
    bool scale_preallocate(int count,int food_count){
        if(count<0||count>neon::capacity||food_count<0||food_count>neon::food_capacity_ceiling)return false;
        neighbor_index.order.reserve(neon::scale_bucket(count,neon::initial_capacity,neon::capacity));
        return world.ensure(count)&&food.ensure(food_count)&&residents.preallocate(count);
    }
    Dictionary scale_memory_profile()const{
        Dictionary out;
        out["motionBytes"]=int64_t(world.allocated_bytes());
        out["foodBytes"]=int64_t(food.allocated_bytes());
        out["ageSlotBytes"]=int64_t(residents.allocated_bytes());
        out["neighborBytes"]=int64_t(neighbor_index.order.capacity()*sizeof(int));
        out["fixedScratchBytes"]=int64_t(neon::capacity*(sizeof(int)+sizeof(uint8_t)+sizeof(bool)));
        // Payload only; excludes allocator/map/string/Godot/render allocations.
        out["trackedPayloadBytes"]=int64_t(world.allocated_bytes()+food.allocated_bytes()+residents.allocated_bytes()+neighbor_index.order.capacity()*sizeof(int));
        const size_t raw_budget=neon::capacity*(4*sizeof(float)+4*sizeof(int32_t)+sizeof(neon::ResidentState::Slot)+3*sizeof(int))+
            neon::food_capacity_ceiling*(sizeof(neon::V)+2*sizeof(int)+sizeof(uint8_t));
        out["rawPayloadTargetBytes"]=int64_t(raw_budget);
        // Old and replacement raw buffers can coexist during reallocation.
        // Not a claim about map/string allocator, frame copies, or whole process RSS.
        out["rawGrowthBudgetBytes"]=int64_t(raw_budget*3);
        out["residentSlots"]=int64_t(residents.slots.size());
        out["motionSlots"]=int64_t(world.x.size());
        out["foodSlots"]=int64_t(food.pos.size());
        return out;
    }
    void set_indexed_neighbors(bool enabled){indexed_neighbors=enabled;}
    bool prepare_food(const PackedVector2Array &positions,const PackedInt32Array &kinds,const PackedInt32Array &used){
        food.n=0;int n=positions.size();if(n>neon::FoodIndex::capacity_food||kinds.size()!=n||used.size()!=n||!food.ensure(n))return false;
        for(int i=0;i<n;++i){if(kinds[i]<0||kinds[i]>4||!positions[i].is_finite())return false;food.pos[i]={positions[i].x,positions[i].y};food.kind[i]=kinds[i];food.used[i]=used[i]!=0;}
        food.rebuild(n);return true;
    }
    int nearest_food(Vector2 p,int mask)const{
        if(!p.is_finite())return -1;
        return food.nearest({p.x,p.y},mask,indexed_neighbors);
    }
    void consume_food(int index){food.consume(index);}
    int nearest_prey(int i)const{
        if(i<0||i>=world.n)return -1;float best=32400.f;int index=-1;
        for(int j=0;j<world.n;++j){if(j==i||world.species[j]==world.species[i]||!(uint32_t(world.diet[i])&(1u<<world.shape[j])))continue;float dx=world.x[j]-world.x[i],dy=world.y[j]-world.y[i],d=dx*dx+dy*dy;if(d<best){best=d;index=j;}}
        return index;
    }
    Vector4 integrate_compact(Vector2 p,Vector2 v,Vector2 desired,Vector2 current,double speed,double dt,Vector2 xb,Vector2 yb,int flags)const{
        const float invalid=std::numeric_limits<float>::quiet_NaN();
        if(!p.is_finite()||!v.is_finite()||!desired.is_finite()||!current.is_finite()||!xb.is_finite()||!yb.is_finite()||!std::isfinite(speed)||!std::isfinite(dt)||speed<0||dt<0||xb.x>=xb.y||yb.x>yb.y||(flags&~7))return Vector4(invalid,invalid,invalid,invalid);
        bool anchored=flags&1,migratory=flags&2,fleeing=flags&4;
        if(!migratory&&!anchored){if(p.x<95)desired.x=std::max(desired.x,float(speed));else if(p.x>1185)desired.x=std::min(desired.x,float(-speed));}
        if(p.y<yb.x)desired.y+=(yb.x-p.y)*2;else if(p.y>yb.y)desired.y-=(p.y-yb.y)*2;
        if(!anchored)desired+=current;else{desired=Vector2();v=Vector2();}
        v=v.lerp(desired.limit_length(speed*(fleeing?1.8:1.3)),std::min(1.0,dt*2.5));p+=v*dt;
        if(migratory){const double width=double(xb.y)-xb.x;double x=std::fmod(double(p.x)-xb.x,width);if(x<0)x+=width;p.x=x+xb.x;}else p.x=std::clamp(p.x,xb.x,xb.y);
        p.y=std::clamp(p.y,yb.x,yb.y);
        return Vector4(p.x,p.y,v.x,v.y);
    }
    PackedVector2Array integrate(Vector2 p,Vector2 v,Vector2 desired,Vector2 current,double speed,double dt,double low,double high,int flags)const{
        auto result=integrate_compact(p,v,desired,current,speed,dt,(flags&2)?Vector2(-640,1920):Vector2(12,1268),Vector2(low,high),flags);
        PackedVector2Array out;
        if(result.is_finite()){out.append(Vector2(result.x,result.y));out.append(Vector2(result.z,result.w));}
        return out;
    }
    String backend()const{
#if defined(__aarch64__) && defined(__ARM_NEON)
        return "arm64-neon";
#else
        return "native-scalar";
#endif
    }
    PackedFloat64Array air_transition(double debt,double remaining,double recovery,double demand,double dt,bool dynamic,bool exposed)const{
        PackedFloat64Array out;
        for(double x:{debt,remaining,recovery,demand,dt})if(!std::isfinite(x)||x<0)return out;
        if(debt>600.0||dt<=0.0)return out;
        auto r=neon::advance_air(debt,remaining,recovery,demand,dt,dynamic,exposed);
        if(!std::isfinite(r.debt)||!std::isfinite(r.recovery))return out;
        out.resize(2);out.set(0,r.debt);out.set(1,r.recovery);return out;
    }
    PackedFloat64Array social_decay_batch(const PackedFloat64Array &rows)const{
        PackedFloat64Array out;
        if(rows.size()%3||rows.size()/3>768)return out;
        for(int i=0;i<rows.size();i+=3){
            if(!std::isfinite(rows[i])||!std::isfinite(rows[i+1])||!std::isfinite(rows[i+2])||rows[i]<0||rows[i]>100||std::abs(rows[i+1])>100||rows[i+2]<0||rows[i+2]>100)return out;
        }
        out.resize(rows.size());auto *p=out.ptrw();
        for(int i=0;i<rows.size();i+=3){auto r=neon::decay_social(rows[i],rows[i+1],rows[i+2]);p[i]=r.familiarity;p[i+1]=r.affinity;p[i+2]=r.rivalry;}
        return out;
    }
    PackedFloat64Array territory_transaction(const PackedFloat64Array &rows)const{
        PackedFloat64Array out;
        if(rows.size()!=8)return out;
        for(int i=0;i<8;++i)if(!std::isfinite(rows[i])||rows[i]<0||(i>=2&&rows[i]>100))return out;
        auto r=neon::territory_duel(rows[0],rows[1],rows[2],rows[3],rows[4],rows[5],rows[6],rows[7]);
        out.resize(6);auto *p=out.ptrw();
        p[0]=r.winner;p[1]=r.energy_a;p[2]=r.energy_b;p[3]=r.stress_a;p[4]=r.stress_b;p[5]=r.loser_health;
        return out;
    }
    PackedFloat64Array birth_funding_transaction(const PackedFloat64Array &rows,double mass)const{
        PackedFloat64Array out;
        if(rows.size()%2||rows.size()/2>neon::capacity)return out;
        out.resize(rows.size());
        if(!neon::birth_funding(rows.ptr(),rows.size()/2,mass,out.ptrw()))return PackedFloat64Array();
        return out;
    }
    PackedFloat64Array condition_batch(const PackedFloat64Array &rows)const{
        PackedFloat64Array out;
        if(rows.size()%3||rows.size()/3>neon::capacity)return out;
        for(int i=0;i<rows.size();i+=3){
            for(int j=0;j<3;++j)if(!std::isfinite(rows[i+j])||rows[i+j]<0)return out;
            if(rows[i]>100||rows[i+1]>100||rows[i+2]>127||rows[i+2]!=std::floor(rows[i+2]))return out;
        }
        out.resize(rows.size());auto *p=out.ptrw();
        for(int i=0;i<rows.size();i+=3){
            auto r=neon::advance_condition(rows[i],rows[i+1],int(rows[i+2]));
            p[i]=r.stress;p[i+1]=r.energy;p[i+2]=r.resting?1.0:0.0;
        }
        return out;
    }
    PackedFloat64Array recycling_batch(const PackedFloat64Array &stocks,double factor)const{
        PackedFloat64Array out;
        if(stocks.size()!=6||!std::isfinite(factor)||factor<0)return out;
        for(int i=0;i<stocks.size();++i)if(!std::isfinite(stocks[i])||stocks[i]<0||!std::isfinite(neon::recycle_request(stocks[i],factor)))return out;
        out.resize(stocks.size());auto *p=out.ptrw();
        for(int i=0;i<stocks.size();++i)p[i]=neon::recycle_request(stocks[i],factor);
        return out;
    }
    PackedFloat64Array remaining_batch(const PackedFloat64Array &rows,double seconds)const{
        PackedFloat64Array out;
        if(rows.size()>neon::capacity||!std::isfinite(seconds)||seconds<0)return out;
        for(int i=0;i<rows.size();++i)if(!std::isfinite(rows[i])||rows[i]<0)return out;
        out.resize(rows.size());auto *p=out.ptrw();
        for(int i=0;i<rows.size();++i)p[i]=neon::advance_remaining(rows[i],seconds);
        return out;
    }
    static std::string native_id(const String &id){auto utf8=id.utf8();return std::string(utf8.get_data(),utf8.length());}
    bool vitals_sync(const PackedStringArray &ids,const PackedFloat64Array &rows){
        if(ids.size()>neon::capacity)return false;
        const int width=ids.is_empty()?4:rows.size()/ids.size();
        if(rows.size()!=ids.size()*width||(width!=4&&width!=8&&width!=10&&width!=14))return false;
        std::vector<std::string> names(ids.size());
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        return vitals.sync(names.data(),rows.ptr(),ids.size(),width);
    }
    bool vitals_add(const String &id,const PackedFloat64Array &row){
        const bool moving=row.size()==8||row.size()==14,phys=row.size()==10||row.size()==14;
        if(row.size()!=4&&!moving&&!phys)return false;
        neon::VitalState::Row values{},motion{};neon::VitalState::Physiology p{};std::copy_n(row.ptr(),4,values.begin());
        if(moving)std::copy_n(row.ptr()+4,4,motion.begin());
        if(phys)std::copy_n(row.ptr()+row.size()-6,6,p.begin());
        return vitals.add(native_id(id),values,moving?&motion:nullptr,phys?&p:nullptr);
    }
    static neon::VitalState::Row motion_row(Vector4 v){return {v.x,v.y,v.z,v.w};}
    static Vector4 invalid_motion(){
        const float x=std::numeric_limits<float>::quiet_NaN();return Vector4(x,x,x,x);
    }
    Vector4 resident_integrate(const String &id,Vector4 expected,Vector2 desired,Vector2 current,double speed,double dt,Vector2 xb,Vector2 yb,int flags){
        auto uid=native_id(id);
        auto opening=motion_row(expected);
        neon::VitalState::Row actual{};
        if(!vitals.motion_read(uid,opening,actual))return invalid_motion();
        auto result=integrate_compact(Vector2(actual[0],actual[1]),Vector2(actual[2],actual[3]),desired,current,speed,dt,xb,yb,flags);
        if(!result.is_finite()||!vitals.motion_commit(uid,opening,motion_row(result)))return invalid_motion();
        return result;
    }
    Vector4 resident_integrate_checked(const String &id,Vector4 expected,Vector2 desired,Vector2 current,double speed,double dt,Vector2 xb,Vector2 yb,int flags,bool blocked){
        auto uid=native_id(id);auto opening=motion_row(expected);
        neon::VitalState::Row actual{};
        if(!vitals.motion_read(uid,opening,actual))return invalid_motion();
        auto result=integrate_compact(Vector2(actual[0],actual[1]),Vector2(actual[2],actual[3]),desired,current,speed,dt,xb,yb,flags);
        if(!result.is_finite())return invalid_motion();
        if(blocked)result=Vector4(actual[0],actual[1],0,0);
        if(!vitals.motion_commit(uid,opening,motion_row(result)))return invalid_motion();
        return result;
    }
    Vector4 resident_ice(const String &id,Vector4 expected,double limit){
        auto uid=native_id(id);
        auto opening=motion_row(expected);
        neon::VitalState::Row actual{};
        if(!std::isfinite(limit)||!vitals.motion_read(uid,opening,actual))return invalid_motion();
        Vector4 result(actual[0],actual[1],actual[2],actual[3]);
        if(double(result.y)<limit){result.y=limit;result.w=std::max(0.f,result.w);}
        if(!result.is_finite()||!vitals.motion_commit(uid,opening,motion_row(result)))return invalid_motion();
        return result;
    }
    double phys_set(const String &id,int field,double expected,double next){return vitals.phys_set(native_id(id),field,expected,next);}
    void phys_clear(){vitals.phys_clear();}
    PackedFloat64Array resident_air(const String &id,double debt,double remaining,double recovery,double demand,double dt,bool dynamic,bool exposed){
        neon::VitalState::Physiology before{};
        auto uid=native_id(id);
        if(!vitals.phys_read(uid,before)||before[0]!=debt||before[1]!=remaining)return PackedFloat64Array();
        auto out=air_transition(before[0],before[1],recovery,demand,dt,dynamic,exposed);
        if(out.size()!=2)return PackedFloat64Array();
        auto next=before;next[0]=out[0];next[1]=out[1];
        if(!vitals.phys_commit(uid,before,next))return PackedFloat64Array();
        return out;
    }
    bool vitals_remove(const String &id){return vitals.remove(native_id(id));}
    double vitals_commit(const String &id,int field,double expected,int op,double amount,double floor){
        return vitals.commit(native_id(id),field,expected,op,amount,floor);
    }
    Dictionary shared_capture_strike(const String &target,double health,double stress,const Array &remote,const Array &hunters,const Array &guards,double scarcity,const Array &remote_guards,const String &counter_target){
        Dictionary out;
        if(!graph_ready||graph_fault||!graph_verify()||remote.size()>16||hunters.size()>3||guards.size()+remote_guards.size()>3)return out;
        auto decode=[&](const Array &rows,std::vector<neon::CaptureStrikeActor> &actors){
            for(int i=0;i<rows.size();++i){
                if(Variant(rows[i]).get_type()!=Variant::DICTIONARY)return false;
                Dictionary r=rows[i];
                if(Variant(r.get("subject",Variant())).get_type()!=Variant::STRING)return false;
                actors.push_back({native_id(String(r["subject"])),double(r.get("power",-1.0)),double(r.get("energy",0.0))});
            }
            return true;
        };
        std::vector<neon::CaptureStrikeActor> a,b,c,d;
        if(!decode(remote,a)||!decode(hunters,b)||!decode(guards,c)||!decode(remote_guards,d))return out;
        neon::CaptureStrikeReceipt receipt;
        if(!neon::capture_strike_transaction(vitals,native_id(target),health,stress,a,b,c,scarcity,receipt,d,native_id(counter_target)))return out;
        out["before"]=receipt.before;out["after"]=receipt.after;out["stress"]=receipt.stress;
        out["unguarded"]=receipt.unguarded;out["applied"]=receipt.applied;
        Dictionary energy;
        for(const auto &r:receipt.energy)energy[String(r.first.c_str())]=r.second;
        out["energy"]=energy;
        Array contributions,defenses;
        for(const auto &r:receipt.contributions){
            Dictionary row;row["subject"]=String(r.subject.c_str());row["units"]=int64_t(r.applied_damage_units);contributions.append(row);
        }
        for(const auto &r:receipt.defenses){
            Dictionary row;row["subject"]=String(r.subject.c_str());row["units"]=int64_t(r.applied_damage_units);defenses.append(row);
        }
        out["contributions"]=contributions;out["defenses"]=defenses;
        out["localNutritionUnits"]=receipt.local_nutrition_units;
        if(!receipt.counter_subject.empty()){
            Dictionary counter;counter["subject"]=String(receipt.counter_subject.c_str());
            counter["before"]=receipt.counter_before;counter["after"]=receipt.counter_after;out["counter"]=counter;
        }
        return out;
    }
    bool shared_vital_matches(const String &subject,int field,double expected){
        if(!graph_ready||graph_fault||!vitals.ready||field<0||field>=4||!std::isfinite(expected))return false;
        const auto it=vitals.rows.find(native_id(subject));
        return it!=vitals.rows.end()&&std::abs(it->second.vital[field]-expected)<=1e-9;
    }
    double shared_source_stage(const String &subject,double health,double energy){
        if(!graph_ready||graph_fault||!graph_verify())return -1.;
        auto staged=vitals;double closing=-1.;
        if(!neon::cooperative_source_transaction(staged,native_id(subject),health,energy,closing))return -1.;
        return closing;
    }
    double shared_counter_stage(const String &subject,double before,int64_t units){
        if(!graph_ready||graph_fault||!graph_verify()||units<0||units>22400000)return -1.;
        auto staged=vitals;double closing=-1.;
        if(!neon::cooperative_counter_transaction(staged,native_id(subject),before,uint64_t(units),closing))return -1.;
        return closing;
    }
    void vitals_clear(){vitals.clear();}
    bool member_sync(const PackedStringArray &ids){
        if(ids.size()>neon::capacity)return false;
        std::vector<std::string> names(ids.size());
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        return identities.sync_members(names.data(),ids.size());
    }
    bool member_commit(const String &id,bool add){return identities.member_commit(native_id(id),add);}
    void member_clear(){identities.clear_members();}
    bool owner_sync(const PackedStringArray &sites,const PackedStringArray &owners){
        if(sites.size()>64||sites.size()!=owners.size())return false;
        std::array<std::string,64> names{},opening{};
        for(int i=0;i<sites.size();++i){names[i]=native_id(sites[i]);opening[i]=native_id(owners[i]);}
        return identities.sync_owners(names.data(),opening.data(),sites.size());
    }
    bool owner_commit(const String &site,const String &expected,const String &desired){
        return identities.owner_commit(native_id(site),native_id(expected),native_id(desired));
    }
    void owner_clear(){identities.clear_owners();}
    int64_t vital_dirty_reset(){return vitals.dirty_reset();}
    Dictionary vital_dirty_collect(int64_t revision){
        Dictionary out;neon::VitalState::DirtyDelta delta;
        if(!vitals.dirty_collect(revision,delta))return out;
        PackedStringArray added,removed,changed;PackedInt32Array masks;PackedFloat64Array values;
        for(const auto &id:delta.added)added.append(String::utf8(id.data(),id.size()));
        for(const auto &id:delta.removed)removed.append(String::utf8(id.data(),id.size()));
        for(const auto &id:delta.changed)changed.append(String::utf8(id.data(),id.size()));
        for(int32_t mask:delta.masks)masks.append(mask);
        values.resize(delta.values.size());std::copy(delta.values.begin(),delta.values.end(),values.ptrw());
        out["base"]=delta.base;out["revision"]=delta.revision;out["added"]=added;out["removed"]=removed;out["changed"]=changed;out["rows"]=values;out["masks"]=masks;
        return out;
    }
    int64_t entity_reset(){return publication.clear();}
    PackedFloat64Array resident_numeric_checkpoint(const PackedStringArray &ids)const{
        PackedFloat64Array out;
        if(ids.size()>neon::capacity)return out;
        std::vector<std::string> names(ids.size());
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        out.resize(ids.size()*14);
        if(!vitals.export_rows(names.data(),ids.size(),out.ptrw(),14))return PackedFloat64Array();
        return out;
    }
    Dictionary entity_publish_residents(int64_t revision,const PackedStringArray &ids,const PackedFloat64Array &ages){
        if(ids.size()>neon::capacity||ages.size()!=ids.size()*2)return Dictionary();
        std::vector<std::string> names(ids.size());
        std::vector<double> committed(size_t(ids.size())*8);
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        if(!vitals.export_rows(names.data(),ids.size(),committed.data(),8))return Dictionary();
        PackedFloat64Array values;values.resize(ids.size()*10);
        auto *out=values.ptrw();
        for(int i=0;i<ids.size();++i){
            std::copy_n(committed.begin()+i*8,8,out+i*10);
            out[i*10+8]=ages[i*2];out[i*10+9]=ages[i*2+1];
        }
        return entity_publish(revision,ids,values);
    }
    Dictionary entity_publish(int64_t revision,const PackedStringArray &ids,const PackedFloat64Array &rows){
        Dictionary out;
        if(ids.size()>neon::capacity||rows.size()!=ids.size()*neon::EntityPublication::width)return out;
        std::vector<std::string> names(ids.size());
        for(int i=0;i<ids.size();++i){auto utf8=ids[i].utf8();names[i]=std::string(utf8.get_data(),utf8.length());}
        neon::EntityPublication::Delta delta;
        if(!publication.commit(revision,names.data(),rows.ptr(),ids.size(),delta))return out;
        PackedStringArray added,removed,changed;
        PackedFloat64Array values;
        for(const auto &id:delta.added)added.append(String::utf8(id.data(),id.size()));
        for(const auto &id:delta.removed)removed.append(String::utf8(id.data(),id.size()));
        for(const auto &id:delta.changed)changed.append(String::utf8(id.data(),id.size()));
        values.resize(delta.values.size());std::copy(delta.values.begin(),delta.values.end(),values.ptrw());
        out["base"]=delta.base;out["revision"]=delta.revision;out["added"]=added;out["removed"]=removed;out["changed"]=changed;out["rows"]=values;
        return out;
    }
    bool stock_sync(const PackedFloat64Array &opening){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        return stocks.sync(opening.ptr(),opening.size());}
    PackedFloat64Array stock_commit(int slot,double expected,double amount,bool add){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;out.resize(2);
        if(!stocks.commit(slot,expected,amount,add,out.ptrw()))return PackedFloat64Array();
        return out;
    }
    void stock_clear(){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        stocks.clear();}
    PackedFloat64Array digest_water_commit(const String &id,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,double target,double nutrients,int layer){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(opening.size()!=6||ledger.size()!=17)return out;
        neon::VitalState::Physiology before{};std::array<double,17> expected{};
        std::copy_n(opening.ptr(),6,before.begin());std::copy_n(ledger.ptr(),17,expected.begin());
        neon::DigestionReceipt receipt;
        out.resize(26+water.count);
        if(!neon::digest_water_transaction(vitals,material,water,native_id(id),before,expected,target,nutrients,layer,receipt))return PackedFloat64Array();
        auto *p=out.ptrw();p[0]=receipt.portion;p[1]=receipt.gain;
        std::copy(receipt.phys.begin(),receipt.phys.end(),p+2);
        std::copy(material.values.begin(),material.values.end(),p+8);
        p[25]=water.total;std::copy_n(water.mass.begin(),water.count,p+26);
        return out;
    }
    // These handles are the existing canonical graph containers, not a
    // periodically imported native copy. No signal is emitted in a commit.
    static bool graph_event_valid(const Array &events,const Dictionary &event,const String &id,int64_t sequence,bool optional){
        if(events.size()>512||sequence<0)return false;
        if(event.is_empty())return optional;
        if(sequence>=1000000000000000LL||!event.has("sequence")||int64_t(event["sequence"])!=sequence+1||String(event.get("uuid",String()))!=id)return false;
        if(!events.is_empty()){
            Variant last=events[events.size()-1];
            if(last.get_type()!=Variant::DICTIONARY)return false;
            Dictionary previous=last;
            if(previous.has("sequence")&&int64_t(previous["sequence"])!=sequence)return false;
        }
        return true;
    }
    static void graph_append(Array &events,const Dictionary &event){
        if(event.is_empty())return;
        events.append(event.duplicate(true));
        if(events.size()>512)events.pop_front();
    }
    // Validate versioned hereditary sources against the private lineage,
    // independent of the GDScript admission gate. Legacy unversioned
    // reservations retain their previous compatibility semantics.
    static bool hereditary_integer(const Variant &raw,double lo,double hi,double &out){
        if(raw.get_type()!=Variant::INT&&raw.get_type()!=Variant::FLOAT)return false;
        out=double(raw);
        return std::isfinite(out)&&out>=lo&&out<=hi&&std::floor(out)==out;
    }
    static bool hereditary_genome(const Variant &raw){
        if(raw.get_type()!=Variant::DICTIONARY)return false;
        Dictionary g=raw;
        if(g.size()!=5||g.get("mutated",Variant()).get_type()!=Variant::BOOL)return false;
        const char *keys[]={"hue","size","speed","boldness"};
        const double lo[]={-0.45,0.65,0.7,0.0},hi[]={0.45,1.4,1.3,1.0};
        for(int i=0;i<4;++i){
            Variant v=g.get(keys[i],Variant());
            if(v.get_type()!=Variant::INT&&v.get_type()!=Variant::FLOAT)return false;
            double x=v;if(!std::isfinite(x)||x<lo[i]||x>hi[i])return false;
        }
        return true;
    }
    static bool hereditary_equal(const Variant &a,const Variant &b){
        if(!hereditary_genome(a)||!hereditary_genome(b))return false;
        Dictionary x=a,y=b;
        if(x["mutated"]!=y["mutated"])return false;
        for(auto key:{"hue","size","speed","boldness"})if(double(x[key])!=double(y[key]))return false;
        return true;
    }
    static bool hereditary_sources(const Dictionary &brood,const Dictionary &lineage){
        if(!brood.has("geneticsVersion"))return !brood.has("sharedGestation");
        double version=0,generation=0;
        if(!hereditary_integer(brood["geneticsVersion"],1,1,version)||!hereditary_integer(brood.get("generation",Variant()),1,1000000,generation))return false;
        Variant raw=brood.get("parents",Variant()),raw_spec=brood.get("spec",Variant());
        if(raw.get_type()!=Variant::ARRAY||raw_spec.get_type()!=Variant::DICTIONARY)return false;
        Array parents=raw;Dictionary spec=raw_spec;
        Variant species=spec.get("id",Variant());
        if(species.get_type()!=Variant::STRING||parents.size()<1||parents.size()>2||!hereditary_genome(brood.get("genome_a",Variant()))||!hereditary_genome(brood.get("genome_b",Variant())))return false;
        if(parents.size()==2&&parents[0]==parents[1])return false;
        const bool shared=brood.has("sharedGestation");
        Dictionary remote;
        if(shared){
            Variant r=brood["sharedGestation"];
            double count=0,rg=0;
            if(r.get_type()!=Variant::DICTIONARY||parents.size()!=2||Variant(parents[0]).get_type()!=Variant::STRING||Variant(parents[1]).get_type()!=Variant::STRING||species!=String("humpback_whale")||brood.get("kind",Variant())!=String("live")||brood.get("carrier",Variant())!=parents[0]||!hereditary_integer(brood.get("count",Variant()),1,1,count))return false;
            remote=r;
            if(remote.size()!=5||remote.get("father",Variant())!=parents[1]||lineage.has(parents[1])||!hereditary_integer(remote.get("generation",Variant()),0,generation-1,rg)||!hereditary_equal(remote.get("genome",Variant()),brood["genome_b"]))return false;
            for(auto key:{"childUUID","planDigest"})if(remote.get(key,Variant()).get_type()!=Variant::STRING)return false;
            String child=remote["childUUID"],digest=remote["planDigest"];
            if(child.length()!=36||digest.length()!=64||child==String(parents[0])||child==String(parents[1])||lineage.has(child))return false;
        }
        double maximum=-1;
        for(int i=0;i<parents.size();++i){
            Variant uid=parents[i];
            if(shared&&i==1){maximum=std::max(maximum,double(remote["generation"]));continue;}
            if(uid.get_type()!=Variant::STRING||String(uid).is_empty()||!lineage.has(uid)||Variant(lineage[uid]).get_type()!=Variant::DICTIONARY)return false;
            Dictionary row=lineage[uid];double previous=0;
            if(row.get("species_id",Variant())!=species||!hereditary_integer(row.get("generation",Variant()),0,generation-1,previous)||!hereditary_equal(row.get("genome",Variant()),brood.get(i==0?"genome_a":"genome_b",Variant())))return false;
            maximum=std::max(maximum,previous);
        }
        return generation==maximum+1&&(parents.size()==2||hereditary_equal(brood["genome_a"],brood["genome_b"]));
    }
    PackedFloat64Array birth_graph_commit(const String &child,const PackedFloat64Array &child_row,const PackedStringArray &ids,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,double mass,const Dictionary &graph){
        Dictionary lineage=graph.get("lineage",Dictionary());
        Dictionary row=graph.get("row",Dictionary());
        Array events=graph.get("events",Array());
        Dictionary event=graph.get("event",Dictionary());
        Dictionary lineage_view=lineage;Array events_view=events;
        if(graph_ready){
            if(graph_fault||!UtilityFunctions::is_same(graph_views["lineage"],lineage)||!UtilityFunctions::is_same(graph_views["events"],events)||!graph_verify())return PackedFloat64Array();
            lineage=graph_roots["lineage"];events=graph_roots["events"];
        }
        if(!graph.has("lineage")||!graph.has("events")||lineage.size()>=neon::lineage_capacity||lineage.has(child)||String(row.get("uuid",String()))!=child||!row.has("parents")||!row.has("children")||!graph_event_valid(events,event,child,int64_t(graph.get("sequence",-1)),true))return PackedFloat64Array();
        Array parents=row["parents"];
        Array children=row["children"];
        if(parents.is_empty()||!children.is_empty()||parents.size()>2)return PackedFloat64Array();
        if(!event.is_empty()&&String(event.get("type",String()))!="creature.life.birth")return PackedFloat64Array();
        Dictionary reservation=graph.get("reservation",Dictionary()),reservation_view=reservation;
        int64_t count=0;
        if(!reservation.is_empty()){
            if(!graph_ready||!graph_roots.has("broods"))return PackedFloat64Array();
            Array broods=graph_views["broods"],owned=graph_roots["broods"];
            bool found=false;
            for(int i=0;i<broods.size();++i)if(UtilityFunctions::is_same(broods[i],reservation)){reservation=owned[i];found=true;break;}
            Variant raw=reservation.get("count",Variant());
            if(!found||(raw.get_type()!=Variant::INT&&raw.get_type()!=Variant::FLOAT))return PackedFloat64Array();
            if(reservation.has("sharedGestation")){
                // Only the detached delivery worker may consume a mature shared reservation.
                const char *scope=std::getenv("NEONOCEAN_SHARED_GESTATION_DIR");
                const char *delivery=std::getenv("NEONOCEAN_SHARED_GESTATION_BIRTH");
                double remaining=0;
                if(!scope||!*scope||!delivery||std::string(delivery)!="1"||!hereditary_sources(reservation,lineage)||!hereditary_integer(reservation.get("remaining_biological",Variant()),0,0,remaining))return PackedFloat64Array();
                Dictionary shared=reservation["sharedGestation"];
                if(shared.get("childUUID",Variant())!=child||parents.size()!=2||ids.size()!=1||ids[0]!=String(parents[0])||!identities.members.count(native_id(String(parents[0])))||identities.members.count(native_id(String(parents[1])))||!std::isfinite(mass)||mass<=0)return PackedFloat64Array();
            }
            const double amount=raw;
            // JSON restores integral generation fields as FLOAT while
            // a newly registered child's generation is INT. Compare
            // validated integral values, never untyped Variant identity.
            const Variant reserved_generation=reservation.get("generation",Variant()), child_generation=row.get("generation",Variant());
            if((reserved_generation.get_type()!=Variant::INT&&reserved_generation.get_type()!=Variant::FLOAT)||(child_generation.get_type()!=Variant::INT&&child_generation.get_type()!=Variant::FLOAT))return PackedFloat64Array();
            const double rg=reserved_generation,cg=child_generation;
            if(!std::isfinite(rg)||!std::isfinite(cg)||rg<1||rg>1000000||std::floor(rg)!=rg||std::floor(cg)!=cg||rg!=cg)return PackedFloat64Array();
            if(!std::isfinite(amount)||amount<1||amount>neon::release_residents||std::floor(amount)!=amount||reservation.get("parents",Variant())!=Variant(parents))return PackedFloat64Array();
            if(reservation.has("geneticsVersion")){
                if(!hereditary_sources(reservation,lineage)||!hereditary_genome(row.get("genome",Variant())))return PackedFloat64Array();
                Dictionary spec=reservation["spec"];
                if(spec.get("id",Variant())!=row.get("species_id",Variant()))return PackedFloat64Array();
            }
            count=int64_t(amount);
        }
        if(graph_ready){
            const auto total=reservation_total(Array(graph_roots["pairs"]),Array(graph_roots["broods"]));
            if(total<0||!reservation_fits(total-(count>0?1:0),1))return PackedFloat64Array();
        }
        Dictionary staged;
        for(int i=0;i<parents.size();++i){
            String parent=parents[i];
            if(parent.is_empty()||parent==child)return PackedFloat64Array();
            if(!lineage.has(parent))continue; // historical archived parent
            Variant raw=staged.has(parent)?staged[parent]:lineage[parent];
            if(raw.get_type()!=Variant::DICTIONARY)return PackedFloat64Array();
            Dictionary base=raw;
            if(!base.has("children")||Variant(base["children"]).get_type()!=Variant::ARRAY)return PackedFloat64Array();
            Dictionary updated=base.duplicate(true);
            Array offspring=updated["children"];
            offspring.append(child);staged[parent]=updated;
        }
        // All graph validation and allocations precede the numeric commit.
        Dictionary new_row=row.duplicate(true);
        auto out=birth_register_commit(child,child_row,ids,opening,ledger,mass);
        if(out.is_empty())return out;
        Array keys=staged.keys();
        for(int i=0;i<keys.size();++i){Variant key=keys[i];lineage[key]=staged[key];}
        lineage[child]=new_row;
        if(count>0)reservation["count"]=count-1;
        graph_append(events,event);
        if(graph_ready){
            for(int i=0;i<keys.size();++i){Variant key=keys[i];lineage_view[key]=detached(staged[key]);}
            lineage_view[child]=new_row.duplicate(true);
            if(count>0)reservation_view["count"]=count-1;
            graph_append(events_view,event);
        }
        if(graph_ready)state_owner.journal.mark(neon::WorldJournal::Graph,(event.is_empty()?1:3)|(count>0?8:0));
        return out;
    }
    Dictionary death_graph_commit(const String &id,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,double body,bool pet,const Dictionary &graph){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        Dictionary out;
        if(opening.size()!=6||ledger.size()!=17||!graph.has("lineage")||!graph.has("events")||!graph.has("detritus"))return out;
        Dictionary lineage=graph["lineage"],patch=graph.get("row",Dictionary()),event=graph.get("event",Dictionary());
        Array events=graph["events"],detritus=graph["detritus"];
        Dictionary lineage_view=lineage;Array events_view=events,detritus_view=detritus;
        if(graph_ready){
            if(graph_fault||!UtilityFunctions::is_same(graph_views["lineage"],lineage)||!UtilityFunctions::is_same(graph_views["events"],events)||!UtilityFunctions::is_same(graph_views["detritus"],detritus)||!graph_verify())return out;
            lineage=graph_roots["lineage"];events=graph_roots["events"];detritus=graph_roots["detritus"];
        }
        if(!lineage.has(id)||!graph_event_valid(events,event,id,int64_t(graph.get("sequence",-1)),false)||String(event.get("type",String()))!="creature.life.death")return out;
        Dictionary previous=lineage[id];
        if(!preserved_genome(previous,patch))return out;
        if(previous.get("death_at",Variant()).get_type()!=Variant::NIL||patch.get("death_at",Variant()).get_type()==Variant::NIL||String(patch.get("uuid",String()))!=id)return out;
        Dictionary closed=patch.duplicate(true);
        Vector2 pos=graph.get("pos",Vector2());
        const bool environment=bool(graph.get("environment",false))&&pos.is_finite();
        neon::VitalState::Physiology before{};std::array<double,17> expected{};
        std::copy_n(opening.ptr(),6,before.begin());std::copy_n(ledger.ptr(),17,expected.begin());
        neon::DeathWorldReceipt receipt;
        neon::CaptureReceipt capture;
        Array local_nutrition;
        neon::CooperativeCapture weighted;
        const bool aggregate_capture=event.has("sharedAggregate");
        const bool weighted_capture=event.has("sharedRemoteParticipant")||aggregate_capture;
        Array meals;
        if(weighted_capture){
            if(!event.has("sharedCertifiedCapture")||!event.has("sharedStrike")||!graph.has("capture"))return out;
            Dictionary certified=event["sharedCertifiedCapture"],strike=event["sharedStrike"];
            Array remotes;
            if(aggregate_capture){
                if(Variant(event.get("sharedRemoteParticipants",Variant())).get_type()!=Variant::ARRAY||
                   Variant(event.get("sharedMeals",Variant())).get_type()!=Variant::ARRAY)return out;
                remotes=event["sharedRemoteParticipants"];meals=event["sharedMeals"];
            }else{
                if(!event.has("sharedMeal"))return out;
                remotes.append(event["sharedRemoteParticipant"]);meals.append(event["sharedMeal"]);
            }
            if(remotes.is_empty()||remotes.size()>15||remotes.size()!=meals.size())return out;
            weighted.certificate=native_id(String(certified.get("certificate",String())));
            weighted.plan_digest=native_id(String(certified.get("planDigest",String())));
            for(int i=0;i<remotes.size();++i){
                if(Variant(remotes[i]).get_type()!=Variant::DICTIONARY||Variant(meals[i]).get_type()!=Variant::DICTIONARY)return out;
                Dictionary remote=remotes[i],meal=meals[i];
                if(remote.get("owner",Variant())!=meal.get("recipient",Variant())||
                   remote.get("scope",Variant())!=meal.get("recipientScope",Variant())||
                   remote.get("subject",Variant())!=meal.get("actor",Variant()))return out;
                if(aggregate_capture&&(remote.get("shareId",Variant())!=meal.get("shareId",Variant())||
                    remote.get("actionId",Variant())!=meal.get("request",Variant())||
                    remote.get("actionDigest",Variant())!=meal.get("actionDigest",Variant())))return out;
                weighted.remote.push_back({native_id(String(remote["owner"])),native_id(String(remote["scope"])),
                    native_id(String(remote["subject"])),native_id(String(remote.get("actionDigest",String()))),
                    native_id(String(remote.get("shareId",String())))});
            }
            if(Variant(strike.get("contributions",Variant())).get_type()!=Variant::ARRAY)return out;
            Array measured=strike["contributions"];
            for(int i=0;i<measured.size();++i){
                if(Variant(measured[i]).get_type()!=Variant::DICTIONARY)return out;
                Dictionary r=measured[i];const double units=r.get("units",-1.0);
                if(!std::isfinite(units)||units<0||units>100000000||std::floor(units)!=units)return out;
                weighted.contributions.push_back({native_id(String(r.get("subject",String()))),uint64_t(units)});
            }
        }
        if(graph.has("capture")){
            if(pet||!graph_ready||Variant(graph["capture"]).get_type()!=Variant::ARRAY)return out;
            Array rows=graph["capture"];
            if((rows.is_empty()&&!aggregate_capture)||rows.size()>neon::release_residents)return out;
            std::vector<neon::CaptureDonor> donors;
            for(int i=0;i<rows.size();++i){
                if(Variant(rows[i]).get_type()!=Variant::DICTIONARY)return out;
                Dictionary row=rows[i];PackedFloat64Array opening=row.get("opening",PackedFloat64Array());
                if(opening.size()!=6||Variant(row.get("id",Variant())).get_type()!=Variant::STRING)return out;
                neon::CaptureDonor donor;donor.id=native_id(String(row["id"]));
                std::copy_n(opening.ptr(),6,donor.opening.begin());
                donor.factor=double(row.get("factor",0.0));donor.efficiency=double(row.get("efficiency",-1.0));
                donors.push_back(donor);
            }
            int remote_members=0;
            if(event.has("sharedCooperation")){
                if((!event.has("sharedMeal")&&!aggregate_capture)||Variant(event["sharedCooperation"]).get_type()!=Variant::DICTIONARY)return out;
                Dictionary cooperation=event["sharedCooperation"];
                if(Variant(cooperation.get("members",Variant())).get_type()!=Variant::ARRAY)return out;
                Array members=cooperation["members"];
                if(members.size()!=rows.size()||members.size()>3)return out;
                for(int i=0;i<rows.size();++i){Dictionary row=rows[i];if(members[i]!=row["id"])return out;}
                remote_members=weighted_capture?0:1;
            }
            if(!neon::capture_death_transaction(vitals,material,identities,water,stocks,native_id(id),before,expected,donors,
                int(graph.get("stockSlot",-2)),double(graph.get("stockOpening",0.0)),double(graph.get("requested",-1.0)),
                environment,detritus.size(),double(graph.get("nutrients",0.0)),int(graph.get("layer",-1)),
                int(graph.get("mineralLayer",-1)),capture,remote_members,weighted_capture?&weighted:nullptr))return out;
            receipt=capture.death;
            PackedFloat64Array predator_rows;predator_rows.resize(donors.size()*6);
            for(size_t i=0;i<donors.size();++i)std::copy(capture.predators[i].begin(),capture.predators[i].end(),predator_rows.ptrw()+i*6);
            // Actual committed local material legs, not declared attack weights.
            for(size_t i=0;i<donors.size();++i){
                Dictionary opening_row=rows[int(i)];
                const auto &n=capture.nutrition[i];
                Dictionary measured;
                measured["subject"]=opening_row["id"];
                measured["consumed"]=n.consumed;
                measured["assimilated"]=n.assimilated;
                measured["gut"]=n.gut;
                measured["overflow"]=n.overflow;
                local_nutrition.append(measured);
            }
            out["predators"]=predator_rows;out["captured"]=capture.captured;out["consumed"]=capture.consumed;
            out["stockRemoved"]=capture.stock_removed;out["gutOverflow"]=capture.gut_overflow;
            const int slot=graph.get("stockSlot",-1);
            if(slot>=0)out["stockClosing"]=stocks.values[slot];
        }else if(!neon::death_world_transaction(vitals,material,identities,water,native_id(id),before,expected,body,pet,environment,detritus.size(),double(graph.get("nutrients",0.0)),int(graph.get("layer",-1)),receipt))return out;
        // Allocation never creates extra material or an extra ledger debit.
        // It partitions the retained physical carcass after the same atomic
        // death commit; the unclaimed remainder stays in the donor ecology.
        const int slots_before=detritus.size();
        neon::DirectedCarcassSplit split{0,receipt.retained};
        Dictionary meal;
        if(event.has("sharedMeal")){
            meal=event["sharedMeal"];
            if(!meal.is_empty()&&!pet){
                if(weighted_capture){
                    split={double(capture.remote_shares[0].units)/1000000.0,capture.ordinary_carcass};
                }else split=neon::split_directed_carcass(receipt.retained,before[5],capture.captured,slots_before);
                Dictionary allocation;
                allocation["version"]=weighted_capture?2:1;
                allocation["openingBody"]=before[5];
                allocation["localCaptured"]=capture.captured;
                allocation["retained"]=receipt.retained;
                allocation["directed"]=split.directed;
                allocation["ordinary"]=split.ordinary;
                allocation["slotsBefore"]=slots_before;
                if(weighted_capture){
                    Dictionary strike=event["sharedStrike"];
                    Array measured=strike["contributions"];
                    allocation["contributions"]=measured.duplicate(true);
                    Dictionary remote=event["sharedRemoteParticipant"];
                    allocation["remoteParticipant"]=remote.duplicate(true);
                    allocation["remoteUnits"]=int64_t(capture.remote_shares[0].units);
                }
                event["sharedMealAllocation"]=allocation;
                event["sharedLocalNutrition"]=local_nutrition;
                // Bind the exact receipt to terminal lineage before both
                // graph projections commit. Event-ring pruning cannot erase it.
                Dictionary settlement;
                settlement["version"]=1;
                settlement["meal"]=meal.duplicate(true);
                settlement["allocation"]=allocation.duplicate(true);
                settlement["localNutrition"]=local_nutrition.duplicate(true);
                if(event.has("sharedCertifiedCapture")){
                    Dictionary certified=event["sharedCertifiedCapture"];
                    settlement["certifiedCapture"]=certified.duplicate(true);
                }
                closed["sharedCaptureSettlement"]=settlement;
            }
        }
        auto append_carcass=[&](double amount,bool directed){
            if(amount<=0)return;
            Dictionary carcass;carcass["pos"]=Vector2(std::clamp(double(pos.x),12.0,1268.0),std::clamp(double(pos.y),35.0,690.0));
            carcass["amount"]=amount;carcass["kind"]="carcass";
            if(directed)carcass["sharedMeal"]=meal.duplicate(true);
            detritus.append(carcass);
            if(graph_ready)detritus_view.append(carcass.duplicate(true));
        };
        if(aggregate_capture){
            Array shares;
            double directed=0;
            for(size_t i=0;i<capture.remote_shares.size();++i){
                const auto &share=capture.remote_shares[i];
                Dictionary row;row["shareId"]=String(share.id.c_str());row["units"]=int64_t(share.units);shares.append(row);
                meal=meals[int(i)];
                const double amount=double(share.units)/1000000.0;
                directed+=amount;append_carcass(amount,true);
            }
            append_carcass(capture.ordinary_carcass,false);
            Dictionary allocation,strike=event["sharedStrike"];
            allocation["version"]=3;allocation["openingBody"]=before[5];allocation["localCaptured"]=capture.captured;
            allocation["retained"]=receipt.retained;allocation["directed"]=directed;allocation["ordinary"]=capture.ordinary_carcass;
            allocation["slotsBefore"]=slots_before;allocation["contributions"]=strike["contributions"];allocation["shares"]=shares;
            Dictionary settlement;settlement["version"]=2;settlement["aggregate"]=event["sharedAggregate"];
            settlement["meals"]=meals.duplicate(true);settlement["allocation"]=allocation.duplicate(true);
            settlement["localNutrition"]=local_nutrition.duplicate(true);settlement["certifiedCapture"]=event["sharedCertifiedCapture"];
            event["sharedAggregateSettlement"]=settlement;closed["sharedCaptureSettlement"]=settlement.duplicate(true);
        }else{
            append_carcass(split.directed,true);append_carcass(split.ordinary,false);
        }
        lineage[id]=closed;graph_append(events,event);
        if(graph_ready){lineage_view[id]=closed.duplicate(true);graph_append(events_view,event);}
        if(graph_ready)state_owner.journal.mark(neon::WorldJournal::Graph,3|(receipt.retained>0?512:0));
        PackedFloat64Array counters,water_rows;
        counters.resize(17);std::copy(material.values.begin(),material.values.end(),counters.ptrw());
        water_rows.resize(water.count+1);water_rows.set(0,water.total);
        for(int i=0;i<water.count;++i)water_rows.set(i+1,water.mass[i]);
        out["ledger"]=counters;out["water"]=water_rows;out["amount"]=receipt.amount;out["overflow"]=receipt.overflow;out["environment"]=environment;
        return out;
    }
    PackedFloat64Array birth_register_commit(const String &child,const PackedFloat64Array &child_row,const PackedStringArray &ids,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,double mass){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if((child_row.size()!=10&&child_row.size()!=14)||ids.size()>neon::capacity||opening.size()!=ids.size()*4||ledger.size()!=17)return out;
        std::vector<std::string> names(ids.size());std::array<double,17> expected{};
        neon::VitalState::Row condition{},motion{};neon::VitalState::Physiology phys{};
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        std::copy_n(ledger.ptr(),17,expected.begin());
        std::copy_n(child_row.ptr(),4,condition.begin());
        if(child_row.size()==14)std::copy_n(child_row.ptr()+4,4,motion.begin());
        std::copy_n(child_row.ptr()+child_row.size()-6,6,phys.begin());
        out.resize(ids.size()*5+17);
        if(!neon::birth_register_transaction(vitals,material,identities,native_id(child),condition,child_row.size()==14?&motion:nullptr,phys,names.data(),ids.size(),opening.ptr(),expected,mass,out.ptrw()))return PackedFloat64Array();
        std::copy(material.values.begin(),material.values.end(),out.ptrw()+ids.size()*5);return out;
    }
    PackedFloat64Array death_remove_commit(const String &id,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,double body,bool removed){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(opening.size()!=6||ledger.size()!=17)return out;
        neon::VitalState::Physiology before{};std::array<double,17> expected{};
        std::copy_n(opening.ptr(),6,before.begin());std::copy_n(ledger.ptr(),17,expected.begin());
        out.resize(17);
        if(!neon::death_remove_transaction(vitals,material,identities,native_id(id),before,expected,body,removed))return PackedFloat64Array();
        std::copy(material.values.begin(),material.values.end(),out.ptrw());return out;
    }
    PackedFloat64Array fund_birth_commit(const PackedStringArray &ids,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,double mass){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(ids.is_empty()||ids.size()>neon::capacity||opening.size()!=ids.size()*4||ledger.size()!=17)return out;
        std::vector<std::string> names(ids.size());std::array<double,17> expected{};
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        std::copy_n(ledger.ptr(),17,expected.begin());
        out.resize(ids.size()*5+17);
        if(!neon::fund_birth_transaction(vitals,material,names.data(),ids.size(),opening.ptr(),expected,mass,out.ptrw()))return PackedFloat64Array();
        std::copy(material.values.begin(),material.values.end(),out.ptrw()+ids.size()*5);return out;
    }
    PackedFloat64Array digest_commit(const String &id,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,double target){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(opening.size()!=6||ledger.size()!=17)return out;
        neon::VitalState::Physiology before{};std::array<double,17> expected{};
        std::copy_n(opening.ptr(),6,before.begin());std::copy_n(ledger.ptr(),17,expected.begin());
        neon::DigestionReceipt receipt;
        out.resize(25);
        if(!neon::digest_transaction(vitals,material,native_id(id),before,expected,target,false,receipt))return PackedFloat64Array();
        auto *p=out.ptrw();p[0]=receipt.portion;p[1]=receipt.gain;
        std::copy(receipt.phys.begin(),receipt.phys.end(),p+2);
        std::copy(material.values.begin(),material.values.end(),p+8);return out;
    }
    PackedFloat64Array drain_commit(const String &id,const PackedFloat64Array &opening,const PackedFloat64Array &ledger,bool removed){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(opening.size()!=6||ledger.size()!=17)return out;
        neon::VitalState::Physiology before{};std::array<double,17> expected{};
        std::copy_n(opening.ptr(),6,before.begin());std::copy_n(ledger.ptr(),17,expected.begin());
        out.resize(17);
        if(!neon::drain_transaction(vitals,material,native_id(id),before,expected,removed))return PackedFloat64Array();
        std::copy(material.values.begin(),material.values.end(),out.ptrw());return out;
    }
    PackedFloat64Array nursing_commit(const String &mother,const String &calf,const PackedFloat64Array &opening,double mass,double factor){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(opening.size()!=6)return out;
        out.resize(6);
        if(!neon::nursing_transfer(vitals,material,native_id(mother),native_id(calf),opening.ptr(),mass,factor,out.ptrw()))return PackedFloat64Array();
        return out;
    }
    PackedFloat64Array resource_cycle_commit(const PackedFloat64Array &opening,double nutrients,const PackedFloat64Array &ledger,const PackedFloat64Array &parameters,const PackedInt32Array &layers){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(opening.size()!=6||ledger.size()!=17||parameters.size()!=6||layers.size()!=2||(parameters[5]!=0&&parameters[5]!=1))return out;
        std::array<double,6> stock_open{};std::array<double,17> ledger_open{};
        std::copy_n(opening.ptr(),6,stock_open.begin());std::copy_n(ledger.ptr(),17,ledger_open.begin());
        neon::ResourceCycleReceipt receipt;
        out.resize(38+water.count);
        if(!neon::resource_cycle(stocks,water,material,stock_open,nutrients,ledger_open,parameters[0],parameters[1],parameters[2],parameters[3],parameters[4],parameters[5]==1,layers[0],layers[1],receipt))return PackedFloat64Array();
        auto *p=out.ptrw();
        std::copy(stocks.values.begin(),stocks.values.end(),p);
        std::copy(receipt.removed.begin(),receipt.removed.end(),p+6);
        std::copy(receipt.added.begin(),receipt.added.end(),p+12);
        p[18]=receipt.grown;p[19]=receipt.recycled;p[20]=water.total;
        std::copy_n(water.mass.begin(),water.count,p+21);
        std::copy(material.values.begin(),material.values.end(),p+21+water.count);return out;
    }
    bool environment_sync(const PackedFloat64Array &values){
        if(!state_owner.environment.sync(values.ptr(),values.size()))return false;
        state_owner.journal.mark(neon::WorldJournal::full);return true;
    }
    double environment_commit(int field,double expected,double value){
        const double result=state_owner.environment.commit(field,expected,value);
        if(std::isfinite(result)&&result!=expected)state_owner.journal.mark(neon::WorldJournal::Environment,uint32_t(1)<<field);
        return result;
    }
    void environment_clear(){
        if(state_owner.environment.ready){
            state_owner.environment.ready=false;
            state_owner.journal.mark(neon::WorldJournal::Environment,neon::WorldJournal::full[neon::WorldJournal::Environment]);
        }
    }
    PackedFloat64Array environment_checkpoint()const{
        PackedFloat64Array out;if(!state_owner.environment.ready)return out;
        out.resize(6);std::copy(state_owner.environment.values.begin(),state_owner.environment.values.end(),out.ptrw());return out;
    }
    PackedInt64Array world_changes(int64_t cursor)const{
        PackedInt64Array out;neon::WorldJournal::Masks masks{};
        if(!state_owner.journal.since(cursor,masks))return out;
        // Legacy five-domain bridge shape remains unchanged.
        out.resize(6);
        out.set(0,state_owner.journal.revision);
        for(int i=0;i<5;++i)out.set(i+1,masks[i]);
        return out;
    }
    PackedInt64Array world_changes_full(int64_t cursor)const{
        PackedInt64Array out;neon::WorldJournal::Masks masks{};
        if(!state_owner.journal.since(cursor,masks))return out;
        out.resize(1+neon::WorldJournal::Domains);
        out.set(0,state_owner.journal.revision);
        for(int i=0;i<neon::WorldJournal::Domains;++i)out.set(i+1,masks[i]);
        return out;
    }
    int64_t renew_read_scope(){return read_scope.renew();}
    Dictionary world_delta_scoped(int64_t generation,const PackedInt64Array &cursor,int width)const{
        if(!read_scope.accepts(generation))return {};
        return world_delta(cursor,width);
    }
    Dictionary world_delta(const PackedInt64Array &cursor,int width)const{
        Dictionary out;
        if(cursor.size()!=3)return out;
        neon::WorldJournal::Masks masks{};
        neon::VitalState::DirtyDelta living;
        neon::ResidentState::AgeChanges ages;
        bool reset=false;
        if(!state_owner.journal.since(cursor[0],masks)||!state_owner.vitals.changes_since(cursor[1],living,reset,width)||!state_owner.ages.changes_since(cursor[2],ages))return out;
        PackedInt64Array next,fields;
        next.append(state_owner.journal.revision);next.append(living.revision);next.append(ages.revision);
        for(auto mask:masks)fields.append(mask);
        PackedStringArray changed,removed,age_ids;
        PackedInt32Array living_masks,age_masks;
        PackedFloat64Array living_values,age_values;
        for(const auto &id:living.changed)changed.append(String::utf8(id.data(),id.size()));
        for(const auto &id:living.removed)removed.append(String::utf8(id.data(),id.size()));
        for(auto mask:living.masks)living_masks.append(mask);
        living_values.resize(living.values.size());std::copy(living.values.begin(),living.values.end(),living_values.ptrw());
        for(const auto &id:ages.ids)age_ids.append(String::utf8(id.data(),id.size()));
        for(auto mask:ages.masks)age_masks.append(mask);
        age_values.resize(ages.values.size());std::copy(ages.values.begin(),ages.values.end(),age_values.ptrw());
        Dictionary vital,age;
        vital["reset"]=reset;vital["changed"]=changed;vital["removed"]=removed;vital["masks"]=living_masks;vital["rows"]=living_values;vital["width"]=width;
        age["reset"]=ages.reset;age["ready"]=state_owner.ages.ready;age["ids"]=age_ids;age["masks"]=age_masks;age["rows"]=age_values;
        out["cursor"]=next;out["fields"]=fields;out["vitals"]=vital;out["ages"]=age;
        return out;
    }
    bool graph_active()const{return graph_ready;}
    bool graph_faulted()const{return graph_fault;}
    bool graph_verify(){
        if(!graph_ready)return true;
        Array keys=graph_roots.keys();
        for(int i=0;i<keys.size();++i){Variant k=keys[i];if(!graph_views.has(k)||graph_roots[k]!=graph_views[k]){graph_fault=true;return false;}}
        return !graph_fault;
    }
    bool graph_verify_roots(const Dictionary &roots){
        if(!graph_ready||graph_fault||roots.size()!=graph_views.size())return false;
        Array keys=graph_views.keys();
        for(int i=0;i<keys.size();++i){
            Variant k=keys[i];
            if(!roots.has(k)||!UtilityFunctions::is_same(roots[k],graph_views[k])){
                graph_fault=true;return false;
            }
        }
        return graph_verify();
    }
    static bool aux_valid(const String &key,const Variant &value){
        if(key=="event"||key=="recovery_kind"){
            if(value.get_type()!=Variant::STRING)return false;
            String s=value;
            return s==""||s=="heatwave"||s=="cold_snap"||s=="storm"||s=="low_oxygen"||s=="algal_bloom"||s=="snow_pulse";
        }
        if(key=="hazard_kind"){
            if(value.get_type()!=Variant::STRING)return false;
            String s=value;return s==""||s=="algal_bloom"||s=="low_oxygen";
        }
        if(key=="migration_window"||key=="vent_enabled")return value.get_type()==Variant::BOOL;
        if(value.get_type()!=Variant::INT&&value.get_type()!=Variant::FLOAT)return false;
        const double x=value;if(!std::isfinite(x))return false;
        if(key=="seasonal")return x>=-1&&x<=1;
        if(key=="sea_ice")return x>=0&&x<=0.92;
        if(key=="daylight"||key=="route_phase")return x>=0&&x<=1;
        if(key=="vent_fuel")return x>=0&&x<=24.00000001;
        if(key=="event_count"||key=="migration_windows"||key=="hazard_count")return x>=0&&x<=1e15&&std::floor(x)==x;
        static const char *positive[]={"clock","event_until","recovery_until","next_event","snow_imported","snow_recycled","vent_fuel_used","vent_fuel_imported","vent_production","hazard_until"};
        for(auto k:positive)if(key==k)return x>=0&&x<=1e15;
        return false;
    }
    bool aux_sync(const Dictionary &opening){
        if(opening.size()!=23)return false;
        Array keys=opening.keys();
        for(int i=0;i<keys.size();++i){String key=keys[i];if(!aux_valid(key,opening[key]))return false;}
        if(graph_ready&&graph_roots.has("bed")){
            // Live auxiliary synchronization cannot silently replace a vent epoch.
            if(auxiliary_ready)return auxiliary==opening;
            Dictionary vent;
            vent["enabled"]=opening["vent_enabled"];vent["fuel"]=opening["vent_fuel"];
            vent["used"]=opening["vent_fuel_used"];vent["imported"]=opening["vent_fuel_imported"];
            vent["production"]=opening["vent_production"];vent["reagents"]=graph_roots["ventReagents"];
            if(!vent_state_valid(vent))return false;
        }
        auxiliary=opening.duplicate(true);auxiliary_ready=true;
        state_owner.journal.mark(neon::WorldJournal::Graph,1u<<14);return true;
    }
    bool aux_commit(const String &key,const Variant &expected,const Variant &value){
        if(!auxiliary_ready||!auxiliary.has(key)||auxiliary[key]!=expected||!aux_valid(key,value))return false;
        if(graph_ready&&graph_roots.has("bed")&&key.begins_with("vent_"))return false;
        if(auxiliary[key]!=value){auxiliary[key]=value;state_owner.journal.mark(neon::WorldJournal::Graph,1u<<14);}
        return true;
    }
    Dictionary aux_checkpoint()const{return auxiliary_ready?auxiliary.duplicate(true):Dictionary();}
    double oxygen_account_commit(double expected,double delta,const String &reason,double opening){
        if(!graph_ready||!graph_roots.has("oxygenFlow")||!state_owner.environment.ready||state_owner.environment.values[0]!=expected||!std::isfinite(delta)||!std::isfinite(opening)||opening<0||reason=="opening")return std::numeric_limits<double>::quiet_NaN();
        Dictionary flow=graph_roots["oxygenFlow"],view=graph_views["oxygenFlow"];
        if(graph_fault||!flow.has(reason)||!view.has(reason)||double(view[reason])!=opening||double(flow[reason])!=opening)return std::numeric_limits<double>::quiet_NaN();
        const double after=std::clamp(expected+delta,0.0,100.0),closing=opening+std::abs(after-expected);
        if(!std::isfinite(closing))return std::numeric_limits<double>::quiet_NaN();
        if(after!=expected){
            state_owner.environment.values[0]=after;flow[reason]=closing;view[reason]=closing;
            neon::WorldJournal::Masks m{};m[neon::WorldJournal::Environment]=1;m[neon::WorldJournal::Graph]=1u<<13;state_owner.journal.mark(m);
        }
        return after;
    }
    static int graph_domain(const String &domain){
        static const char *names[]={"lineage","events","pairs","broods","social","sites","contests","cooldowns","retreats","detritus","environmentHistory","environmentPhases","ventReagents","oxygenFlow"};
        for(int i=0;i<14;++i)if(domain==names[i])return i;
        return -1;
    }
    static bool graph_roots_valid(const Dictionary &roots){
        if(roots.size()!=10&&roots.size()!=14&&roots.size()!=15)return false;
        const char *dicts[]={"lineage","social","contests","cooldowns","retreats"};
        const char *arrays[]={"events","pairs","broods","sites","detritus"};
        for(auto k:dicts)if(roots.get(k,Variant()).get_type()!=Variant::DICTIONARY)return false;
        for(auto k:arrays)if(roots.get(k,Variant()).get_type()!=Variant::ARRAY)return false;
        if(roots.size()>=14){
            for(auto k:{"environmentPhases","ventReagents","oxygenFlow"})if(roots.get(k,Variant()).get_type()!=Variant::DICTIONARY)return false;
            if(roots.get("environmentHistory",Variant()).get_type()!=Variant::ARRAY)return false;
        }
        if(roots.size()==15){
            Variant b=roots.get("bed",Variant());
            if(b.get_type()!=Variant::DICTIONARY||!bed_valid(Dictionary(b)))return false;
        }
        // A candidate graph bind / unified world restore is also a write
        // boundary. Do not trust versioned gestations merely because the
        // caller supplied a whole replacement root rather than a command.
        const Dictionary lineage=roots["lineage"];
        const Array broods=roots["broods"];
        for(int i=0;i<broods.size();++i){
            Variant item=broods[i];
            if(item.get_type()!=Variant::DICTIONARY)return false;
            if(!hereditary_sources(Dictionary(item),lineage))return false;
        }
        return true;
    }
    bool graph_bind(const Dictionary &roots,const Ref<RandomNumberGenerator> &world_random,const Ref<RandomNumberGenerator> &life_random){
        if(world_random.is_null()||life_random.is_null()||!graph_roots_valid(roots))return false;
        // Native-private authoritative graph. The existing script containers
        // are detached compatibility projections, not authoritative aliases.
        graph_roots=roots.duplicate(true);graph_views=roots.duplicate(false);graph_read_cache.clear();auxiliary_ready=false;
        world_rng=world_random;life_rng=life_random;graph_ready=true;graph_fault=false;
        state_owner.journal.mark(neon::WorldJournal::Graph,0xffff);return true;
    }
    void graph_clear(){
        if(graph_ready)state_owner.journal.mark(neon::WorldJournal::Graph,0xffff);
        graph_ready=false;graph_fault=false;graph_roots.clear();graph_views.clear();graph_read_cache.clear();auxiliary_ready=false;world_rng.unref();life_rng.unref();
    }
    // Internal rule-layer commands address the bound graph or one of its
    // nested rows. The rule layer chooses values; this gateway writes them.
    static Variant detached(const Variant &value){
        if(value.get_type()==Variant::DICTIONARY){Dictionary d=value;return d.duplicate(true);}
        if(value.get_type()==Variant::ARRAY){Array a=value;return a.duplicate(true);}
        return value;
    }
    // Resolve the existing projection handle to the corresponding private
    // container. No periodic deep comparison of the entire graph.
    static bool graph_target(const Variant &view,const Variant &owner,const Variant &target,Variant &result,int depth=0){
        if(view.get_type()!=owner.get_type())return false;
        if(UtilityFunctions::is_same(view,target)){result=owner;return true;}
        if(depth>=3)return false;
        if(view.get_type()==Variant::DICTIONARY){
            Dictionary v=view,o=owner;
            if(target.get_type()==Variant::DICTIONARY){
                Dictionary row=target;
                if(row.has("uuid")&&v.has(row["uuid"])&&o.has(row["uuid"])&&UtilityFunctions::is_same(v[row["uuid"]],target)){result=o[row["uuid"]];return true;}
            }
            Array keys=v.keys();
            for(int i=0;i<keys.size();++i){
                Variant k=keys[i],child=v[k];
                if(o.has(k)&&(child.get_type()==Variant::DICTIONARY||child.get_type()==Variant::ARRAY)&&graph_target(child,o[k],target,result,depth+1))return true;
            }
        }else if(view.get_type()==Variant::ARRAY){
            Array v=view,o=owner;if(v.size()!=o.size())return false;
            for(int i=0;i<v.size();++i){Variant child=v[i];if((child.get_type()==Variant::DICTIONARY||child.get_type()==Variant::ARRAY)&&graph_target(child,o[i],target,result,depth+1))return true;}
        }
        return false;
    }
    static int64_t reservation_count(const Variant &value){
        if(value.get_type()!=Variant::DICTIONARY)return -1;
        Dictionary row=value;Variant raw=row.get("count",Variant());
        if(raw.get_type()!=Variant::INT&&raw.get_type()!=Variant::FLOAT)return -1;
        const double n=raw;
        if(!std::isfinite(n)||n<0||n>neon::release_residents||std::floor(n)!=n)return -1;
        return int64_t(n);
    }
    static int64_t reservation_total(const Array &pairs,const Array &broods){
        int64_t n=0;
        for(const Array *rows:{&pairs,&broods})for(int i=0;i<rows->size();++i){
            const auto count=reservation_count((*rows)[i]);
            if(count<0)return -1;
            n+=count;
            if(n>neon::release_residents)return -1;
        }
        return n;
    }
    bool reservation_fits(int64_t total,int new_members=0)const{
        if(!identities.members_ready||total<0)return false;
        Dictionary lineage=graph_roots["lineage"];
        return neon::scale_admits(int64_t(identities.members.size()),total,int64_t(lineage.size()),new_members);
    }
    static bool breeding_origin(const Variant &raw,const Variant &mother,const Variant &father){
        if(raw.get_type()!=Variant::DICTIONARY||mother.get_type()!=Variant::STRING||father.get_type()!=Variant::STRING||mother==father)return false;
        Dictionary value=raw;
        if(value.size()!=3||value.get("mother",Variant())!=mother||value.get("father",Variant())!=father||value.get("request",Variant()).get_type()!=Variant::STRING)return false;
        String request=value["request"];
        if(request.length()!=64)return false;
        for(int i=0;i<64;++i){auto c=request[i];if(!((c>='0'&&c<='9')||(c>='a'&&c<='f')))return false;}
        return true;
    }
    bool scale_reserve(const String &domain,const Dictionary &row,const Dictionary &previous){
        if(!graph_ready||graph_fault||(domain!="pairs"&&domain!="broods")||!graph_verify())return false;
        Array pairs=graph_roots["pairs"],broods=graph_roots["broods"];
        Array pv=graph_views["pairs"],bv=graph_views["broods"];
        const auto total=reservation_total(pairs,broods),count=reservation_count(row);
        if(total<0||count<=0||!identities.members_ready)return false;
        if(domain=="pairs"){
            const auto a=native_id(String(row.get("a",String()))),b=native_id(String(row.get("b",String())));
            if(a==b||!identities.members.count(a)||!identities.members.count(b))return false;
        }else{
            Variant raw=row.get("parents",Variant());
            if(raw.get_type()!=Variant::ARRAY)return false;
            Array parents=raw;
            if(parents.size()<1||parents.size()>2)return false;
            if(!hereditary_sources(row,Dictionary(graph_roots["lineage"])))return false;
            if(row.has("sharedGestation")){
                for(int i=0;i<broods.size();++i){
                    Dictionary old=broods[i];
                    if(old.get("carrier",Variant())==row.get("carrier",Variant()))return false;
                    if(old.has("sharedGestation")&&Dictionary(old["sharedGestation"]).get("childUUID",Variant())==Dictionary(row["sharedGestation"]).get("childUUID",Variant()))return false;
                }
            }
            std::set<std::string> seen;
            for(int i=0;i<parents.size();++i){
                if(Variant(parents[i]).get_type()!=Variant::STRING)return false;
                auto id=native_id(String(parents[i]));
                if(!seen.insert(id).second)return false;
                if(row.has("sharedGestation")&&i==1){if(identities.members.count(id)||!previous.is_empty())return false;}
                else if(!identities.members.count(id))return false;
            }
        }
        int index=-1;int64_t credit=0;
        if(!previous.is_empty()){
            if(domain!="broods")return false;
            for(int i=0;i<pv.size();++i)if(UtilityFunctions::is_same(pv[i],previous)){index=i;break;}
            if(index<0)return false;
            credit=reservation_count(pairs[index]);
            Dictionary pair=pairs[index];
            Variant raw=row.get("parents",Variant());
            if(raw.get_type()!=Variant::ARRAY)return false;
            Array parents=raw;
            if(parents.size()!=2||parents[0]!=pair.get("a",Variant())||parents[1]!=pair.get("b",Variant())||credit<count)return false;
        }
        if(domain=="pairs"&&row.has("sharedBreedingOrigin")&&!breeding_origin(row["sharedBreedingOrigin"],row.get("a",Variant()),row.get("b",Variant())))return false;
        if(domain=="broods"){
            const bool inherited=index>=0&&Dictionary(pairs[index]).has("sharedBreedingOrigin");
            if(row.has("sharedBreedingOrigin")!=inherited)return false;
            if(inherited){
                Dictionary pair=pairs[index];
                if(row.has("sharedGestation")||row["sharedBreedingOrigin"]!=pair["sharedBreedingOrigin"]||
                    !breeding_origin(row["sharedBreedingOrigin"],pair.get("a",Variant()),pair.get("b",Variant())))return false;
            }
        }
        if(!reservation_fits(total-credit+count))return false;
        Dictionary owner=row.duplicate(true),view=row.duplicate(true);
        if(index>=0){pairs.remove_at(index);pv.remove_at(index);}
        if(domain=="pairs"){pairs.append(owner);pv.append(view);}
        else{broods.append(owner);bv.append(view);}
        state_owner.journal.mark(neon::WorldJournal::Graph,domain=="pairs"?4u:(index>=0?12u:8u));
        return true;
    }
    // A previously registered valid genotype is immutable even through
    // the generic graph writer. Normal lineage metadata, death settlement,
    // child-link append and archive removal retain their existing routes.
    static bool preserved_genome(const Dictionary &old_row,const Variant &replacement){
        if(!hereditary_genome(old_row.get("genome",Variant())))return true;
        if(replacement.get_type()!=Variant::DICTIONARY)return false;
        Dictionary next=replacement;
        if(!hereditary_equal(old_row["genome"],next.get("genome",Variant())))return false;
        // A valid genome without its original lineage identity is not an
        // authoritative source. Legacy missing metadata stays compatible.
        for(auto field:{"uuid","species_id","parents","origin","born_at"})
            if(old_row.has(field)&&(!next.has(field)||old_row[field]!=next[field]))return false;
        if(old_row.has("generation")){
            double before=0,after=0;
            if(!hereditary_integer(old_row["generation"],0,1000000,before)||!hereditary_integer(next.get("generation",Variant()),0,1000000,after)||before!=after)return false;
        }
        return true;
    }
    bool hereditary_graph_write(const String &domain,const Variant &canonical,int op,const Variant &key,const Variant &value){
        if(domain=="lineage"&&canonical.get_type()==Variant::DICTIONARY){
            Dictionary row=canonical;
            Dictionary lineage=graph_roots["lineage"];
            if(UtilityFunctions::is_same(row,lineage)){
                if(op==0&&lineage.has(key)&&Variant(lineage[key]).get_type()==Variant::DICTIONARY)
                    return preserved_genome(Dictionary(lineage[key]),value);
                if(op==6&&value.get_type()==Variant::DICTIONARY){
                    Dictionary changes=value;Array keys=changes.keys();
                    for(int i=0;i<keys.size();++i){
                        Variant k=keys[i];
                        if(lineage.has(k)&&Variant(lineage[k]).get_type()==Variant::DICTIONARY&&!preserved_genome(Dictionary(lineage[k]),changes[k]))return false;
                    }
                }
                return true;
            }
            if(hereditary_genome(canonical))return false;
            if(hereditary_genome(row.get("genome",Variant()))){
                if(op==7)return false;
                if(op==0||op==1||op==6){
                    Dictionary proposed=row.duplicate(true);
                    if(op==0)proposed[key]=value;
                    else if(op==1)proposed.erase(key);
                    else if(value.get_type()==Variant::DICTIONARY)proposed.merge(Dictionary(value),true);
                    else return false;
                    if(!preserved_genome(row,proposed))return false;
                }
            }
        }
        if(domain=="lineage"&&canonical.get_type()==Variant::ARRAY){
            // A direct command on a bound parent list must not change
            // ancestry even when it does not replace the containing row.
            Dictionary lineage=graph_roots["lineage"];
            Array keys=lineage.keys();
            for(int i=0;i<keys.size();++i){
                Variant item=lineage[keys[i]];
                if(item.get_type()!=Variant::DICTIONARY)continue;
                Dictionary row=item;
                if(hereditary_genome(row.get("genome",Variant()))&&row.has("parents")&&UtilityFunctions::is_same(row["parents"],canonical))return false;
            }
        }
        if(domain=="pairs"||domain=="broods"){
            Array root=graph_roots[domain],views=graph_views[domain];
            if(canonical.get_type()==Variant::ARRAY&&UtilityFunctions::is_same(canonical,root)){
                if(op==2&&value.get_type()==Variant::DICTIONARY&&Dictionary(value).has("sharedBreedingOrigin"))return false;
                if(op==5&&value.get_type()==Variant::ARRAY){
                    Array proposed=value;
                    for(int i=0;i<proposed.size();++i){
                        Variant item=proposed[i];
                        if(item.get_type()!=Variant::DICTIONARY||!Dictionary(item).has("sharedBreedingOrigin"))continue;
                        bool retained=false;
                        for(int j=0;j<views.size();++j)if(UtilityFunctions::is_same(views[j],item)){retained=true;break;}
                        if(!retained)return false;
                    }
                }
            }
            if(canonical.get_type()==Variant::DICTIONARY){
                Dictionary row=canonical;
                if((op==0||op==1)&&key==String("sharedBreedingOrigin"))return false;
                if(op==6&&value.get_type()==Variant::DICTIONARY&&Dictionary(value).has("sharedBreedingOrigin"))return false;
                if(op==7&&row.has("sharedBreedingOrigin"))return false;
            }
            for(int i=0;i<root.size();++i){
                if(Variant(root[i]).get_type()!=Variant::DICTIONARY)continue;
                Dictionary row=root[i];
                if(!row.has("sharedBreedingOrigin"))continue;
                Variant source=row["sharedBreedingOrigin"],found;
                if(graph_target(source,source,canonical,found))return false;
            }
        }
        if(domain=="broods"){
            Dictionary lineage=graph_roots["lineage"];
            if(canonical.get_type()==Variant::ARRAY){
                Array root=graph_roots["broods"];
                if(UtilityFunctions::is_same(canonical,root)){
                    if(op==2&&value.get_type()==Variant::DICTIONARY&&!hereditary_sources(Dictionary(value),lineage))return false;
                    if(op==5&&value.get_type()==Variant::ARRAY){
                        Array proposed=value;
                        // Existing pending reservations may be carried forward.
                        // New versioned payloads must prove their sources.
                        Array views=graph_views["broods"];
                        for(int i=0;i<proposed.size();++i){
                            Variant item=proposed[i];
                            bool existing=false;
                            for(int j=0;j<views.size();++j)if(UtilityFunctions::is_same(views[j],item)){existing=true;break;}
                            if(!existing&&item.get_type()==Variant::DICTIONARY&&!hereditary_sources(Dictionary(item),lineage))return false;
                        }
                    }
                    return true;
                }
            }
            // No direct edit of a conception-time genome, generation,
            // parents or species payload. Countdown/position/carrier and
            // reservation accounting still use the existing graph writer.
            if(canonical.get_type()==Variant::DICTIONARY){
                Dictionary row=canonical;
                if(row.has("geneticsVersion")){
                    if(op==7)return false;
                    for(auto k:{"geneticsVersion","genome_a","genome_b","generation","parents","spec","sharedGestation"}){
                        if((op==0||op==1)&&key==String(k))return false;
                        if(op==6&&value.get_type()==Variant::DICTIONARY&&Dictionary(value).has(k))return false;
                    }
                    return true;
                }
                if(hereditary_genome(canonical))return false;
            }
            // Refuse nested writes into a versioned source payload, even
            // through a retained writable compatibility handle.
            Array broods=graph_roots["broods"];
            for(int i=0;i<broods.size();++i){
                if(Variant(broods[i]).get_type()!=Variant::DICTIONARY)continue;
                Dictionary row=broods[i];
                if(!row.has("geneticsVersion"))continue;
                for(auto k:{"genome_a","genome_b","parents","spec","sharedGestation"}){
                    Variant source=row.get(k,Variant()),found;
                    if(graph_target(source,source,canonical,found))return false;
                }
            }
        }
        return true;
    }
    bool graph_mutate(const String &domain,const Variant &container,int operation,const Variant &key,const Variant &value){
        const int slot=graph_domain(domain);Variant canonical;
        // A public immutable snapshot is never an authorized writer handle.
        // Reject without faulting the owner: a read-only caller cannot poison it.
        if(container.get_type()==Variant::DICTIONARY&&Dictionary(container).is_read_only())return false;
        if(container.get_type()==Variant::ARRAY&&Array(container).is_read_only())return false;
        if(graph_ready&&graph_roots.has("bed")&&domain=="ventReagents")return false;
        if(!graph_ready||graph_fault||slot<0||!graph_roots.has(domain)||!graph_target(graph_views[domain],graph_roots[domain],container,canonical)){if(graph_ready)graph_fault=true;return false;}
        if(!hereditary_graph_write(domain,canonical,operation,key,value))return false;
        if(domain=="pairs"||domain=="broods"){
            Array pairs=graph_roots["pairs"],broods=graph_roots["broods"];
            const auto total=reservation_total(pairs,broods);
            if(total<0)return false;
            if(operation==2||operation==5){
                int64_t next=total;
                if(operation==2){
                    const auto count=reservation_count(value);if(count<=0)return false;next+=count;
                }else{
                    if(value.get_type()!=Variant::ARRAY)return false;
                    Array proposed=value;
                    next=domain=="pairs"?reservation_total(proposed,broods):reservation_total(pairs,proposed);
                }
                if(next<0||(next>total&&!reservation_fits(next)))return false;
            }
            if(operation==0&&key==String("count")){
                Dictionary row=canonical;
                Dictionary proposed=row.duplicate(true);proposed["count"]=value;
                const auto before=reservation_count(row),after=reservation_count(proposed);
                if(before<0||after<0||(after>before&&!reservation_fits(total-before+after)))return false;
            }
        }
        if(container.get_type()==Variant::DICTIONARY&&canonical.get_type()==Variant::DICTIONARY){
            Dictionary v=container,o=canonical;
            if(operation==0||operation==1){
                if(v.has(key)!=o.has(key)||(v.has(key)&&v[key]!=o[key])){graph_fault=true;return false;}
                if(operation==0){if(o.has(key)&&o[key]==value)return true;o[key]=detached(value);v[key]=detached(value);}
                else {if(!o.has(key))return true;o.erase(key);v.erase(key);}
            }else if(operation==6){
                if(value.get_type()!=Variant::DICTIONARY||v!=o){graph_fault=true;return false;}
                Dictionary changes=value,owned=changes.duplicate(true);o.merge(owned,true);v.merge(changes.duplicate(true),true);
            }else if(operation==7){
                if(v!=o){graph_fault=true;return false;}if(o.is_empty())return true;o.clear();v.clear();
            }else {graph_fault=true;return false;}
        }else if(container.get_type()==Variant::ARRAY&&canonical.get_type()==Variant::ARRAY){
            Array v=container,o=canonical;
            if(v!=o){graph_fault=true;return false;}
            if(operation==2){o.append(detached(value));v.append(detached(value));}
            else if(operation==3){o.erase(value);v.erase(value);}
            else if(operation==4){int64_t i=key;if(i<0||i>=o.size()){graph_fault=true;return false;}o.remove_at(i);v.remove_at(i);}
            else if(operation==7){if(o.is_empty())return true;o.clear();v.clear();}
            else if(operation==5){
                if(value.get_type()!=Variant::ARRAY){graph_fault=true;return false;}
                Array source=value;if(o==source)return true;
                Array projected=source.duplicate(false),owned=source.duplicate(true);
                for(int i=0;i<projected.size();++i){
                    Variant item=projected[i];bool internal=false;
                    for(int j=0;j<v.size();++j)if(UtilityFunctions::is_same(item,v[j])){internal=true;break;}
                    if(!internal)projected[i]=detached(item);
                }
                o.clear();o.append_array(owned);v.clear();v.append_array(projected);
            }else {graph_fault=true;return false;}
        }else {graph_fault=true;return false;}
        state_owner.journal.mark(neon::WorldJournal::Graph,uint32_t(1)<<slot);return true;
    }
    // Validate every substrate compartment and both independent conservation
    // equations before committing the bounded bed candidate.
    static bool number(const Variant &v,double &out){
        if(v.get_type()!=Variant::INT&&v.get_type()!=Variant::FLOAT)return false;
        out=double(v);return std::isfinite(out)&&out>=0.0;
    }
    static bool number_at(const Dictionary &d,const char *key,double &out){
        return number(d.get(key,Variant()),out);
    }
    static bool bed_valid(const Dictionary &d){
        if(d.size()!=10)return false;
        double rev=0,co=0,so=0,c=0,s=0,a=0,x=0,p=0,r=0;
        if(!number_at(d,"revision",rev)||rev!=1||!number_at(d,"carbonateOpening",co)||co!=24||
           !number_at(d,"sedimentOpening",so)||so!=24||!number_at(d,"carbonate",c)||
           !number_at(d,"suspended",s)||!number_at(d,"accreted",a)||!number_at(d,"dissolved",x)||
           !number_at(d,"deposited",p)||!number_at(d,"resuspended",r))return false;
        Variant raw=d.get("cells",Variant());
        if(raw.get_type()!=Variant::DICTIONARY)return false;
        Dictionary cells=raw;
        if(cells.size()>48)return false;
        double reef=0,sed=0;
        Array keys=cells.keys();
        for(int i=0;i<keys.size();++i){
            Variant k=keys[i];if(k.get_type()!=Variant::STRING)return false;
            String key=k;
            if(!key.is_valid_int()||key.to_int()<0||key.to_int()>=48||String::num_int64(key.to_int())!=key)return false;
            Variant cell=cells[k];if(cell.get_type()!=Variant::DICTIONARY)return false;
            Dictionary row=cell;double re=0,se=0,g=0,al=0;
            if(row.size()!=4||!number_at(row,"reef",re)||re>6||!number_at(row,"sediment",se)||se>6||
               !number_at(row,"grass",g)||g>1||!number_at(row,"algae",al)||al>1)return false;
            reef+=re;sed+=se;
        }
        const double eps=0.00001;
        return std::abs(c+reef-24)<=eps&&std::abs(s+sed-24)<=eps&&
               std::abs(a-x-reef)<=eps&&std::abs(p-r-sed)<=eps;
    }
    bool bed_commit(const Dictionary &projection,const Dictionary &candidate){
        if(!graph_ready||graph_fault||!graph_roots.has("bed"))return false;
        Dictionary owner=graph_roots["bed"],view=graph_views["bed"];
        if(!UtilityFunctions::is_same(view,projection)||owner!=view){graph_fault=true;return false;}
        if(!bed_valid(candidate))return false;
        if(owner==candidate)return true;
        owner.merge(candidate.duplicate(true),true);
        view.merge(candidate.duplicate(true),true);
        state_owner.journal.mark(neon::WorldJournal::Graph,1u<<15);return true;
    }
    static bool vent_valid(const Dictionary &v){
        double fuel=0,used=0,imported=0,prod=0;
        if(!number_at(v,"fuel",fuel)||fuel>24.00000001||!number_at(v,"used",used)||
           !number_at(v,"imported",imported)||!number_at(v,"production",prod))return false;
        const double e=std::max(0.00001,used*1e-10);
        if(std::abs(fuel+used-24-imported)>e||std::abs(used-prod*4)>e)return false;
        Variant raw=v.get("reagents",Variant());if(raw.get_type()!=Variant::DICTIONARY)return false;
        Dictionary r=raw;if(r.size()!=12)return false;
        double rev=0,b=0,co=0,oo=0,c=0,o=0,ci=0,oi=0,x=0,s=0,w=0,org=0;
        if(!number_at(r,"revision",rev)||rev!=1||!number_at(r,"baselineProduction",b)||
           !number_at(r,"carbonOpening",co)||co!=6||!number_at(r,"oxygenOpening",oo)||oo!=6||
           !number_at(r,"carbon",c)||c>6||!number_at(r,"oxygen",o)||o>6||
           !number_at(r,"carbonImported",ci)||!number_at(r,"oxygenImported",oi)||
           !number_at(r,"extent",x)||!number_at(r,"sulfurProduct",s)||
           !number_at(r,"waterProduct",w)||!number_at(r,"organicEquivalent",org))return false;
        const double eps=std::max(0.00001,x*1e-10);
        return std::abs(b+x-prod)<=eps&&std::abs(co+ci-x-c)<=eps&&std::abs(oo+oi-x-o)<=eps&&
               std::abs(s-4*x)<=eps&&std::abs(w-3*x)<=eps&&std::abs(org-x)<=eps;
    }
    static bool vent_state_valid(const Dictionary &v){
        if(v.size()!=6||v.get("enabled",Variant()).get_type()!=Variant::BOOL)return false;
        if(bool(v["enabled"]))return vent_valid(v);
        for(auto key:{"fuel","used","imported","production"}){
            double n=0;if(!number_at(v,key,n)||n!=0)return false;
        }
        Variant r=v.get("reagents",Variant());
        return r.get_type()==Variant::DICTIONARY&&Dictionary(r).is_empty();
    }
    bool vent_matches(const Dictionary &v){
        if(!graph_ready||graph_fault||!auxiliary_ready||!graph_roots.has("ventReagents")||!vent_state_valid(v))return false;
        if(auxiliary["vent_enabled"]!=v["enabled"]||auxiliary["vent_fuel"]!=v["fuel"]||
           auxiliary["vent_fuel_used"]!=v["used"]||auxiliary["vent_fuel_imported"]!=v["imported"]||
           auxiliary["vent_production"]!=v["production"]||
           graph_roots["ventReagents"]!=v["reagents"]||graph_views["ventReagents"]!=v["reagents"]){
            graph_fault=true;return false;
        }
        return true;
    }
    void publish_vent(const Dictionary &v){
        auxiliary["vent_enabled"]=v["enabled"];auxiliary["vent_fuel"]=v["fuel"];auxiliary["vent_fuel_used"]=v["used"];
        auxiliary["vent_fuel_imported"]=v["imported"];auxiliary["vent_production"]=v["production"];
        Dictionary owner=graph_roots["ventReagents"],view=graph_views["ventReagents"],r=v["reagents"];
        owner.clear();view.clear();owner.merge(r.duplicate(true),true);view.merge(r.duplicate(true),true);
    }
    Dictionary vent_initialize_commit(const Dictionary &opening,bool enable,const String &biome){
        if(!vent_matches(opening))return Dictionary();
        if(enable&&(bool(opening["enabled"])||(biome!="pacific_deep"&&biome!="atlantic_deep"&&biome!="indian_deep")))return Dictionary();
        if(!enable&&!biome.is_empty())return Dictionary();
        Dictionary next,r;
        next["enabled"]=enable;next["fuel"]=enable?24.0:0.0;
        next["used"]=0.0;next["imported"]=0.0;next["production"]=0.0;
        if(enable){
            r["revision"]=1;r["baselineProduction"]=0.0;r["carbonOpening"]=6.0;r["oxygenOpening"]=6.0;
            r["carbon"]=6.0;r["oxygen"]=6.0;r["carbonImported"]=0.0;r["oxygenImported"]=0.0;
            r["extent"]=0.0;r["sulfurProduct"]=0.0;r["waterProduct"]=0.0;r["organicEquivalent"]=0.0;
        }
        next["reagents"]=r;
        if(!vent_state_valid(next))return Dictionary();
        if(next!=opening){publish_vent(next);state_owner.journal.mark(neon::WorldJournal::Graph,(1u<<12)|(1u<<14));}
        return next;
    }
    Dictionary vent_recharge_commit(const Dictionary &opening,double dt){
        if(!vent_matches(opening)||!bool(opening["enabled"])||!std::isfinite(dt)||dt<=0)return Dictionary();
        Dictionary next=opening.duplicate(true),r=next["reagents"];
        const double fuel=next["fuel"],recharge=std::min(24-fuel,dt*0.002);
        next["fuel"]=fuel+recharge;next["imported"]=double(next["imported"])+recharge;
        for(auto key:{"carbon","oxygen"}){
            const String k=key,import_key=k+String("Imported");const double prev=r[k];
            const double amount=std::min(6-prev,dt*(k=="carbon"?0.0005:0.0003));
            r[k]=prev+amount;r[import_key]=double(r[import_key])+amount;
        }
        if(!vent_valid(next))return Dictionary();
        if(next!=opening){publish_vent(next);state_owner.journal.mark(neon::WorldJournal::Graph,(1u<<12)|(1u<<14));}
        return next;
    }
    Dictionary vent_react_commit(const String &id,const Dictionary &opening,const PackedFloat64Array &phys,
                                  const PackedFloat64Array &ledger,const Dictionary &req){
        Dictionary out;
        if(!vent_matches(opening)||!bool(opening["enabled"])||!graph_roots.has("oxygenFlow")||!state_owner.environment.ready||
           phys.size()!=6||ledger.size()!=17)return out;
        double desired=0,factor=0,efficiency=0,nutrients=0,oxygen=0,respiration=0,layer_n=0,overflow_n=0;
        if(!number_at(req,"desired",desired)||!number_at(req,"factor",factor)||factor<=0||
           !number_at(req,"efficiency",efficiency)||efficiency>1||!number_at(req,"nutrients",nutrients)||
           !number_at(req,"oxygen",oxygen)||oxygen<=20||oxygen>100||
           !number_at(req,"respiration",respiration)||!number_at(req,"layer",layer_n)||
           !number_at(req,"overflowLayer",overflow_n)||layer_n>=water.count||overflow_n>=water.count||
           std::floor(layer_n)!=layer_n||std::floor(overflow_n)!=overflow_n)return out;
        Dictionary flow=graph_roots["oxygenFlow"],flow_view=graph_views["oxygenFlow"];
        if(!flow.has("respiration")||flow!=flow_view||double(flow["respiration"])!=respiration||
           state_owner.environment.values[0]!=oxygen){graph_fault=true;return out;}
        auto uid=native_id(id);
        neon::VitalState::Physiology before{},after{};
        if(!vitals.phys_read(uid,before)||!std::equal(before.begin(),before.end(),phys.ptr()))return out;
        auto next_m=material;auto next_w=water;
        Dictionary next=opening.duplicate(true),r=next["reagents"];
        desired=std::min({desired,double(next["fuel"])*0.25,double(r["carbon"]),double(r["oxygen"])});
        double mass=0;
        if(!next_w.transfer(next_m,nutrients,int(layer_n),desired,false,false,ledger.ptr(),mass))return out;
        if(mass<=0){out["mass"]=0.0;return out;}
        after=before;
        const double assimilation=std::min(mass*efficiency,std::max(0.0,100-before[2])/factor);
        after[2]+=assimilation*factor;after[3]+=assimilation;
        const double waste=std::max(0.0,mass-assimilation);
        const double retained=std::min(waste,std::max(0.0,25-before[4])),overflow=waste-retained;
        after[4]+=retained;next_m.values[1]+=assimilation;next_m.values[4]+=retained;
        double accepted=0;
        if(overflow>0&&!next_w.transfer(next_m,next_w.total,int(overflow_n),overflow,true,false,next_m.values.data(),accepted))return out;
        for(double x:next_m.values)if(!std::isfinite(x)||x<0)return out;
        next["fuel"]=std::max(0.0,double(next["fuel"])-mass*4);next["used"]=double(next["used"])+mass*4;
        next["production"]=double(next["production"])+mass;
        r["carbon"]=std::max(0.0,double(r["carbon"])-mass);r["oxygen"]=std::max(0.0,double(r["oxygen"])-mass);
        r["extent"]=double(r["extent"])+mass;r["sulfurProduct"]=double(r["sulfurProduct"])+mass*4;
        r["waterProduct"]=double(r["waterProduct"])+mass*3;r["organicEquivalent"]=double(r["organicEquivalent"])+mass;
        const double oxygen_after=std::clamp(oxygen-mass*0.5,0.0,100.0),respiration_after=respiration+std::abs(oxygen_after-oxygen);
        if(!vent_valid(next)||!neon::VitalState::valid_phys(after)||!std::isfinite(respiration_after))return out;
        PackedFloat64Array rows;
        rows.resize(2+next_w.count+17);auto *p=rows.ptrw();p[0]=mass;p[1]=next_w.total;
        std::copy_n(next_w.mass.begin(),next_w.count,p+2);
        std::copy(next_m.values.begin(),next_m.values.end(),p+2+next_w.count);
        // No validation or callbacks after the first authoritative mutation.
        neon::NativeWorldState::NumericFence fence(state_owner);
        if(!vitals.phys_commit(uid,before,after))return Dictionary();
        material=next_m;water=next_w;state_owner.environment.values[0]=oxygen_after;
        flow["respiration"]=respiration_after;flow_view["respiration"]=respiration_after;publish_vent(next);
        state_owner.journal.mark(neon::WorldJournal::Graph,(1u<<12)|(1u<<13)|(1u<<14));
        out["mass"]=mass;out["overflow"]=overflow;out["oxygen"]=oxygen_after;out["digest"]=after[2];
        out["reserve"]=after[3];out["gut"]=after[4];out["water"]=rows;out["vent"]=next;
        return out;
    }
    static void freeze_projection(Variant value){
        if(value.get_type()==Variant::DICTIONARY){
            Dictionary d=value;Array keys=d.keys();
            for(int i=0;i<keys.size();++i)freeze_projection(d[keys[i]]);
            d.make_read_only();
        }else if(value.get_type()==Variant::ARRAY){
            Array a=value;for(int i=0;i<a.size();++i)freeze_projection(a[i]);
            a.make_read_only();
        }
    }
    // One bounded native call at the lifecycle boundary. No genome copy,
    // per-frame traversal or new writable genotype store.
    bool hereditary_verify_roster(const Array &residents)const{
        if(!graph_ready||graph_fault||residents.size()>neon::release_residents)return false;
        Dictionary lineage=graph_roots["lineage"];
        for(int i=0;i<residents.size();++i){
            Variant raw=residents[i];
            if(raw.get_type()!=Variant::DICTIONARY)return false;
            Dictionary c=raw;
            Variant uid=c.get("uuid",Variant()),spec=c.get("spec",Variant());
            if(uid.get_type()!=Variant::STRING||spec.get_type()!=Variant::DICTIONARY)return false;
            Variant entry=lineage.get(uid,Variant());
            if(entry.get_type()!=Variant::DICTIONARY)return false;
            Dictionary row=entry;
            Variant g=row.get("genome",Variant()),live=c.get("genome",Variant());
            if(!hereditary_genome(g)&&!hereditary_genome(live))continue; // legacy unversioned invalid pair; no promotion
            if(!hereditary_equal(g,live)||row.get("species_id",Variant())!=Dictionary(spec).get("id",Variant())||row.get("death_at",Variant()).get_type()!=Variant::NIL||row.get("removed_at",Variant()).get_type()!=Variant::NIL)return false;
            double rg=0,cg=0;
            if(!hereditary_integer(row.get("generation",Variant()),0,1000000,rg)||!hereditary_integer(c.get("generation",Variant()),0,1000000,cg)||rg!=cg||row.get("parents",Variant())!=c.get("parents",Variant()))return false;
        }
        return true;
    }
    Dictionary hereditary_resident(const String &id,const String &species)const{
        if(!graph_ready||graph_fault||id.is_empty()||species.is_empty())return Dictionary();
        Dictionary lineage=graph_roots["lineage"];
        Variant raw=lineage.get(id,Variant());
        if(raw.get_type()!=Variant::DICTIONARY)return Dictionary();
        Dictionary row=raw;
        if(row.get("species_id",Variant())!=Variant(species)||row.get("death_at",Variant()).get_type()!=Variant::NIL||row.get("removed_at",Variant()).get_type()!=Variant::NIL||!hereditary_genome(row.get("genome",Variant())))return Dictionary();
        // Publish only a detached immutable genotype, not a mutable row
        // or a second numerical owner. No full graph copy for a read.
        Dictionary result=Dictionary(row["genome"]).duplicate(true);
        freeze_projection(result);
        return result;
    }
    Variant graph_read(const String &domain){
        const int slot=domain=="bed"?15:graph_domain(domain);
        if(!graph_ready||slot<0||!graph_roots.has(domain))return Variant();
        const int64_t stamp=state_owner.journal.fields[neon::WorldJournal::Graph][slot];
        if(!graph_read_cache.has(domain)||graph_read_stamps[slot]!=stamp){
            Variant published=detached(graph_roots[domain]);
            freeze_projection(published);
            graph_read_cache[domain]=published;graph_read_stamps[slot]=stamp;
        }
        return graph_read_cache[domain];
    }
    Dictionary graph_checkpoint()const{
        if(!graph_ready||world_rng.is_null()||life_rng.is_null())return Dictionary();
        Dictionary out=graph_roots.duplicate(true);
        out["worldRng"]=String::num_int64(static_cast<int64_t>(world_rng->get_state()));
        out["lifeRng"]=String::num_int64(static_cast<int64_t>(life_rng->get_state()));
        out["auxiliary"]=aux_checkpoint();
        freeze_projection(out);
        return out;
    }
    int64_t world_restore(const Dictionary &input,const Ref<RandomNumberGenerator> &world_random,const Ref<RandomNumberGenerator> &life_random){
        Dictionary roots=input.get("graph",Dictionary());
        if(world_random.is_null()||life_random.is_null()||!graph_roots_valid(roots))return -1;
        PackedStringArray ids=input.get("ids",PackedStringArray());
        PackedFloat64Array vital=input.get("vitals",PackedFloat64Array()),age=input.get("ages",PackedFloat64Array()),
            stocks_in=input.get("stocks",PackedFloat64Array()),env=input.get("environment",PackedFloat64Array()),
            ledger=input.get("material",PackedFloat64Array()),water_in=input.get("water",PackedFloat64Array());
        PackedFloat64Array spatial_in=input.get("waterSpatial",PackedFloat64Array());
        PackedFloat64Array boundary_in=input.get("waterBoundary",PackedFloat64Array());
        if(!boundary_in.is_empty()&&(boundary_in[0]!=-1&&boundary_in[0]!=0&&boundary_in[0]!=1))return -1;
        if(!spatial_in.is_empty()&&spatial_in.size()!=water_in.size()/2*neon::WaterState::columns)return -1;
        PackedInt32Array layout=input.get("slots",PackedInt32Array());
        const int width=int(input.get("width",0));
        if(ids.size()>neon::capacity||(width!=10&&width!=14)||vital.size()!=ids.size()*width||age.size()!=ids.size()*4||
           (!layout.is_empty()&&layout.size()!=ids.size())||stocks_in.size()!=6||env.size()!=6||ledger.size()!=17||water_in.size()%2||water_in.size()>16)return -1;
        std::vector<std::string> names(ids.size());
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        neon::WorldRestoreInput in;
        in.ids=names.data();in.vital=vital.ptr();in.age=age.ptr();in.layout=layout.is_empty()?nullptr:layout.ptr();in.count=ids.size();in.width=width;
        std::copy_n(stocks_in.ptr(),6,in.stocks.begin());std::copy_n(env.ptr(),6,in.environment.begin());std::copy_n(ledger.ptr(),17,in.material.begin());
        in.nutrients=double(input.get("nutrients",-1.0));in.water=water_in.ptr();in.layers=water_in.size()/2;in.water_spatial=spatial_in.is_empty()?nullptr:spatial_in.ptr();
        if(!boundary_in.is_empty()){
            in.boundary_direction=int(boundary_in[0]);in.boundary_count=boundary_in.size()-1;
            in.boundary_budget=boundary_in.ptr()+1;
        }
        if(!neon::restore_numeric_world(state_owner,in))return -1;
        graph_bind(roots,world_random,life_random);
        return residents.revision;
    }
    Dictionary world_checkpoint(const PackedStringArray &ids)const{
        Dictionary out;
        if(ids.size()>neon::capacity||!residents.ready||residents.count!=ids.size()||!stocks.ready||!water.ready||!material.ready||!state_owner.environment.ready||!graph_ready)return out;
        std::vector<std::string> names(ids.size());
        PackedFloat64Array vital,ages,stock_rows,ledger,environment,water_rows;
        PackedInt32Array layout;
        vital.resize(ids.size()*14);ages.resize(ids.size()*4);layout.resize(ids.size());
        for(int i=0;i<ids.size();++i){
            names[i]=native_id(ids[i]);const int slot=residents.order[i];const auto &row=residents.slots[slot];
            if(row.uuid!=names[i])return Dictionary();
            ages.set(i*4,row.age);ages.set(i*4+1,row.companion);ages.set(i*4+2,row.maturity);ages.set(i*4+3,row.lifespan);layout.set(i,slot);
        }
        if(!vitals.export_rows(names.data(),ids.size(),vital.ptrw(),14))return Dictionary();
        stock_rows.resize(6);std::copy(stocks.values.begin(),stocks.values.end(),stock_rows.ptrw());
        ledger.resize(17);std::copy(material.values.begin(),material.values.end(),ledger.ptrw());
        environment.resize(6);std::copy(state_owner.environment.values.begin(),state_owner.environment.values.end(),environment.ptrw());
        water_rows.resize(water.count*2);for(int i=0;i<water.count;++i){water_rows.set(i*2,water.mass[i]);water_rows.set(i*2+1,water.fraction[i]);}
        out["ids"]=ids;out["vitals"]=vital;out["ages"]=ages;out["slots"]=layout;out["stocks"]=stock_rows;out["material"]=ledger;
        out["environment"]=environment;out["water"]=water_rows;out["waterSpatial"]=water_spatial();out["waterBoundary"]=water_boundary_checkpoint();out["nutrients"]=water.total;out["graph"]=graph_checkpoint();
        return out;
    }
    bool water_sync(double total,const PackedFloat64Array &rows){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        return rows.size()%2==0&&water.sync(total,rows.ptr(),rows.size()/2);
    }
    PackedFloat64Array water_spatial()const{
        PackedFloat64Array out;if(!water.ready)return out;
        out.resize(water.count*neon::WaterState::columns);
        for(int i=0;i<water.count;++i)std::copy(water.spatial[i].begin(),water.spatial[i].end(),out.ptrw()+i*neon::WaterState::columns);
        return out;
    }
    bool water_sync_spatial(double total,const PackedFloat64Array &rows,const PackedFloat64Array &weights){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        auto candidate=water;
        if(rows.size()%2||!candidate.sync(total,rows.ptr(),rows.size()/2)||!candidate.restore_spatial(weights.ptr(),weights.size()))return false;
        water=candidate;return true;
    }
    PackedFloat64Array water_advect_2d(double vx,double vy,double dt){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        PackedFloat64Array out;if(!water.advect_2d(vx,vy,dt))return out;
        out.resize(water.count);std::copy_n(water.mass.begin(),water.count,out.ptrw());return out;
    }
    PackedFloat64Array water_boundary_checkpoint()const{
        PackedFloat64Array out;
        if(!water.ready||water.boundary_direction==-2)return out;
        out.append(double(water.boundary_direction));
        if(water.boundary_direction>=0)for(int i=0;i<water.count;++i)out.append(water.boundary_budget[i]);
        return out;
    }
    bool water_boundary_restore(const PackedFloat64Array &budget){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        if(!water.ready)return false;
        if(budget.is_empty())return water.restore_boundary(-2,nullptr,0);
        if(budget[0]!=-1&&budget[0]!=0&&budget[0]!=1)return false;
        return water.restore_boundary(int(budget[0]),budget.ptr()+1,budget.size()-1);
    }
    PackedFloat64Array water_advect_shared(double vx,double vy,double dt){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        PackedFloat64Array out;if(!water.advect_shared(vx,vy,dt))return out;
        out.resize(water.count);std::copy_n(water.mass.begin(),water.count,out.ptrw());return out;
    }
    PackedFloat64Array water_mix(double rate){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(!water.mix(rate))return out;
        out.resize(water.count);std::copy_n(water.mass.begin(),water.count,out.ptrw());return out;
    }
    PackedFloat64Array water_advect(double velocity,double dt){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        PackedFloat64Array out;if(!water.advect(velocity,dt))return out;
        out.resize(water.count);std::copy_n(water.mass.begin(),water.count,out.ptrw());return out;
    }
    PackedFloat64Array water_transfer(double expected,int layer,double amount,bool deposit,bool external,const PackedFloat64Array &ledger){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        
        PackedFloat64Array out;if(ledger.size()!=17)return out;
        out.resize(19+water.count);double actual=0;
        if(!water.transfer(material,expected,layer,amount,deposit,external,ledger.ptr(),actual))return PackedFloat64Array();
        auto *p=out.ptrw();p[0]=actual;p[1]=water.total;
        std::copy_n(water.mass.begin(),water.count,p+2);
        std::copy(material.values.begin(),material.values.end(),p+2+water.count);return out;
    }
    bool material_sync(const PackedFloat64Array &rows){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        return material.sync(rows.ptr(),rows.size());}
    double material_add(int slot,double expected,double amount){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        return material.add(slot,expected,amount);}
    void material_clear(){
        neon::NativeWorldState::NumericFence mutation(state_owner);
        material.clear();}
    PackedFloat64Array material_checkpoint()const{
        PackedFloat64Array out;if(!material.ready)return out;
        out.resize(neon::MaterialState::size);std::copy(material.values.begin(),material.values.end(),out.ptrw());return out;
    }
    int64_t resident_reconcile(int64_t revision,const PackedStringArray &ids,const PackedStringArray &edited,const PackedFloat64Array &rows){
        if(ids.size()>neon::capacity||edited.size()>ids.size()||rows.size()!=edited.size()*4)return -1;
        std::vector<std::string> names(ids.size()),changes(edited.size());
        for(int i=0;i<ids.size();++i)names[i]=native_id(ids[i]);
        for(int i=0;i<edited.size();++i)changes[i]=native_id(edited[i]);
        const int64_t updated=residents.reconcile(revision,names.data(),ids.size(),changes.data(),rows.ptr(),edited.size());
        if(updated>=0)state_owner.journal.mark(neon::WorldJournal::Age,neon::WorldJournal::full[neon::WorldJournal::Age]);
        return updated;
    }
    int64_t resident_sync(const PackedStringArray &ids,const PackedFloat64Array &rows){
        if(ids.size()>neon::capacity||rows.size()!=ids.size()*4){residents.invalidate();return -1;}
        std::vector<std::string> names(ids.size());
        for(int i=0;i<ids.size();++i){
            auto utf8=ids[i].utf8();
            names[i]=std::string(utf8.get_data(),utf8.length());
        }
        const int64_t updated=residents.sync(names.data(),rows.ptr(),ids.size());
        if(updated>=0)state_owner.journal.mark(neon::WorldJournal::Age,neon::WorldJournal::full[neon::WorldJournal::Age]);
        return updated;
    }
    PackedFloat64Array resident_age_plan(int64_t revision,double seconds)const{
        PackedFloat64Array out;
        if(!residents.matches(revision))return out;
        out.resize(residents.count*6);
        if(!residents.plan(revision,seconds,out.ptrw()))return PackedFloat64Array();
        return out;
    }
    Dictionary resident_checkpoint(int64_t revision)const{
        Dictionary out;
        if(!residents.matches(revision))return out;
        PackedStringArray ids;
        PackedInt32Array slots;
        PackedFloat64Array rows;
        for(int i=0;i<residents.count;++i){
            int j=residents.order[i];const auto &s=residents.slots[j];
            ids.append(String::utf8(s.uuid.data(),s.uuid.size()));slots.append(j);
            rows.append(s.age);rows.append(s.companion);rows.append(s.maturity);rows.append(s.lifespan);
        }
        out["schemaVersion"]=1;out["revision"]=revision;out["ids"]=ids;out["slots"]=slots;out["rows"]=rows;
        return out;
    }
    Dictionary resident_advance(int64_t revision,double seconds){
        Dictionary out;
        if(!residents.matches(revision))return out;
        PackedFloat64Array plan;plan.resize(residents.count*6);
        const int64_t next=residents.advance(revision,seconds,plan.ptrw());
        if(next>=0&&residents.dirty_count>0)state_owner.journal.mark(neon::WorldJournal::Age,3);
        if(next<0)return out;
        out["revision"]=next;out["plan"]=plan;
        return out;
    }
    Dictionary resident_delta(int64_t base,int64_t revision)const{
        Dictionary out;
        if(base<0||!residents.matches(revision)||base!=residents.dirty_base)return out;
        PackedStringArray ids;PackedInt32Array slots;PackedFloat64Array rows;
        for(int i=0;i<residents.dirty_count;++i){
            const int j=residents.dirty_slots[i];const auto &s=residents.slots[j];
            ids.append(String::utf8(s.uuid.data(),s.uuid.size()));slots.append(j);
            rows.append(s.age);rows.append(s.companion);
        }
        out["base"]=base;out["revision"]=revision;out["ids"]=ids;out["slots"]=slots;out["rows"]=rows;
        return out;
    }
    int64_t resident_restore(int schema,const PackedStringArray &ids,const PackedFloat64Array &rows,const PackedInt32Array &slots){
        if(schema!=1||ids.size()>neon::capacity||rows.size()!=ids.size()*4||slots.size()!=ids.size())return -1;
        std::vector<std::string> names(ids.size());
        for(int i=0;i<ids.size();++i){auto utf8=ids[i].utf8();names[i]=std::string(utf8.get_data(),utf8.length());}
        const int64_t updated=residents.restore(names.data(),rows.ptr(),slots.ptr(),ids.size());
        if(updated>=0)state_owner.journal.mark(neon::WorldJournal::Age,neon::WorldJournal::full[neon::WorldJournal::Age]);
        return updated;
    }
    void resident_clear(){residents.clear();state_owner.journal.mark(neon::WorldJournal::Age,neon::WorldJournal::full[neon::WorldJournal::Age]);}
    PackedFloat64Array age_batch(const PackedFloat64Array &rows,double biological_seconds)const{
        PackedFloat64Array out;
        if(rows.size()%4!=0||rows.size()/4>neon::capacity||!std::isfinite(biological_seconds)||biological_seconds<=0)return out;
        const int n=rows.size()/4;
        for(int i=0;i<n;++i){
            const int k=i*4;
            for(int j=0;j<4;++j)if(!std::isfinite(rows[k+j])||rows[k+j]<0)return out;
            if(rows[k+2]<=0||rows[k+3]<=0||!std::isfinite(rows[k]+biological_seconds))return out;
        }
        out.resize(n*6);
        auto *p=out.ptrw();
        for(int i=0;i<n;++i){
            const int k=i*4;
            auto step=neon::advance_age(rows[k],rows[k+1],rows[k+2],rows[k+3],biological_seconds);
            p[i*6]=step.age;p[i*6+1]=step.companion;p[i*6+2]=step.stage;
            p[i*6+3]=step.previous_growth;p[i*6+4]=step.growth;p[i*6+5]=step.old?1:0;
        }
        return out;
    }
    void set_shared_motion_profiles(bool enabled){shared_motion_enabled=enabled;if(!enabled)motion_profiles.clear();}
    PackedVector2Array desired_batch(const PackedInt32Array &shapes,const PackedFloat64Array &speeds,const PackedFloat64Array &phases,const PackedFloat64Array &dirs,double now){
        PackedVector2Array out;
        int n=shapes.size();
        if(n<0||n>neon::capacity||speeds.size()!=n||phases.size()!=n||dirs.size()!=n||!std::isfinite(now))return out;
        for(int i=0;i<n;++i)if(shapes[i]<0||shapes[i]>25||!std::isfinite(speeds[i])||!std::isfinite(phases[i])||!std::isfinite(dirs[i]))return out;
        out.resize(n);
        auto *p=out.ptrw();
        if(shared_motion_enabled)motion_profiles.resize(n);
        for(int i=0;i<n;++i){
            int shape=shapes[i];double speed=speeds[i];
            if(shared_motion_enabled){
                auto &profile=motion_profiles[i];
                if(!profile||!neon::SharedMotionProfiles::matches(*profile,shape,speed))
                    profile=neon::SharedMotionProfiles::acquire(shape,speed);
                if(profile){shape=profile->shape;speed=profile->speed;}
            }
            auto v=neon::desired(shape,speed,phases[i],dirs[i],now);p[i]=Vector2(v.x,v.y);
        }
        return out;
    }
    PackedVector3Array neighbor_exact_batch(const PackedVector2Array &positions,const PackedVector2Array &velocities,const PackedInt32Array &shapes,const PackedInt32Array &species,const PackedInt32Array &flags,const PackedVector3Array &previous,const PackedInt32Array &offsets,const PackedInt32Array &entries){
        PackedVector3Array out;
        world.n=0;
        const int n=positions.size();
        if(n<0||n>neon::capacity||velocities.size()!=n||shapes.size()!=n||species.size()!=n||flags.size()!=n||previous.size()!=n||offsets.size()!=n+1||entries.size()>n*n||offsets[0]!=0||offsets[n]!=entries.size())return out;
        auto &s=world;
        if(!s.ensure(n))return out;
        for(int i=0;i<n;++i){
            if(shapes[i]<0||shapes[i]>25||!positions[i].is_finite()||!velocities[i].is_finite()||!previous[i].is_finite()||offsets[i]<0||offsets[i+1]<offsets[i]||offsets[i+1]>entries.size())return out;
            s.x[i]=positions[i].x;s.y[i]=positions[i].y;s.vx[i]=velocities[i].x;s.vy[i]=velocities[i].y;
            s.shape[i]=shapes[i];s.species[i]=species[i];s.diet[i]=0;s.flags[i]=flags[i];
        }
        s.n=n;
        out.resize(n);
        auto *p=out.ptrw();
        std::array<int,neon::capacity> indices{};
        std::array<uint8_t,neon::capacity> threats{};
        for(int i=0;i<n;++i){
            const int count=offsets[i+1]-offsets[i];
            const int32_t *row=count?entries.ptr()+offsets[i]:nullptr;
            if(!neon::decode_exact_row(s,row,count,indices,threats)||(!(s.flags[i]&32)&&count!=0)){
                s.n=0;return PackedVector3Array();
            }
            if(!(s.flags[i]&32)){p[i]=previous[i];continue;}
            auto v=neon::neighbors(s,i,false,indices.data(),count,threats.data());
            p[i]=Vector3(v.v.x,v.v.y,v.flee?1:0);
        }
        return out;
    }
    PackedVector3Array neighbor_batch(const PackedVector2Array &positions,const PackedVector2Array &velocities,const PackedInt32Array &shapes,const PackedInt32Array &species,const PackedInt32Array &diets,const PackedInt32Array &flags,const PackedVector3Array &previous){
        PackedVector3Array out;
        world.n=0; // rejected input cannot leave a stale/partially updated snapshot
        int n=positions.size();
        if(n<0||n>neon::capacity||velocities.size()!=n||shapes.size()!=n||species.size()!=n||diets.size()!=n||flags.size()!=n||previous.size()!=n)return out;
        auto &s=world;
        if(!s.ensure(n))return out;
        for(int i=0;i<n;++i){
            if(shapes[i]<0||shapes[i]>25||!positions[i].is_finite()||!velocities[i].is_finite()||!previous[i].is_finite())return out;
            s.x[i]=positions[i].x;s.y[i]=positions[i].y;s.vx[i]=velocities[i].x;s.vy[i]=velocities[i].y;
            s.shape[i]=shapes[i];s.species[i]=species[i];s.diet[i]=diets[i];s.flags[i]=flags[i];
        }
        s.n=n;
        if(indexed_neighbors)neighbor_index.rebuild(s);
        out.resize(n);
        auto *p=out.ptrw();
        for(int i=0;i<n;++i){
            if(!(s.flags[i]&32)){p[i]=previous[i];continue;}
            auto v=indexed_neighbors?neighbor_index.solve(s,i):neon::neighbors(s,i);
            p[i]=Vector3(v.v.x,v.v.y,v.flee?1:0);
        }
        return out;
    }
};
void initialize_neon(ModuleInitializationLevel level){if(level==MODULE_INITIALIZATION_LEVEL_SCENE)ClassDB::register_class<NeonMotionKernel>();}
void terminate_neon(ModuleInitializationLevel){}
extern "C" {
GDExtensionBool GDE_EXPORT neon_motion_init(GDExtensionInterfaceGetProcAddress addr,GDExtensionClassLibraryPtr lib,GDExtensionInitialization *init){
    GDExtensionBinding::InitObject obj(addr,lib,init);
    obj.register_initializer(initialize_neon);obj.register_terminator(terminate_neon);
    obj.set_minimum_library_initialization_level(MODULE_INITIALIZATION_LEVEL_SCENE);return obj.init();
}
}
