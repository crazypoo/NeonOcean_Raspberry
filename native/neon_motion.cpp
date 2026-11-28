#include "motion_kernel.h"
#include <godot_cpp/classes/ref_counted.hpp>
#include <godot_cpp/core/class_db.hpp>
#include <godot_cpp/godot.hpp>
#include <godot_cpp/variant/packed_int32_array.hpp>
#include <godot_cpp/variant/packed_float64_array.hpp>
#include <godot_cpp/variant/packed_vector2_array.hpp>
#include <godot_cpp/variant/packed_vector3_array.hpp>
using namespace godot;
class NeonMotionKernel : public RefCounted {
    GDCLASS(NeonMotionKernel,RefCounted)
protected:
    static void _bind_methods(){
        ClassDB::bind_method(D_METHOD("api_version"),&NeonMotionKernel::api_version);
        ClassDB::bind_method(D_METHOD("backend"),&NeonMotionKernel::backend);
        ClassDB::bind_method(D_METHOD("desired_batch","shapes","speeds","phases","dirs","now"),&NeonMotionKernel::desired_batch);
        ClassDB::bind_method(D_METHOD("neighbor_batch","positions","velocities","shapes","species","diets","flags","previous"),&NeonMotionKernel::neighbor_batch);
    }
public:
    int api_version()const{return 1;}
    String backend()const{
#if defined(__aarch64__) && defined(__ARM_NEON)
        return "arm64-neon";
#else
        return "native-scalar";
#endif
    }
    PackedVector2Array desired_batch(const PackedInt32Array &shapes,const PackedFloat64Array &speeds,const PackedFloat64Array &phases,const PackedFloat64Array &dirs,double now){
        PackedVector2Array out;
        int n=shapes.size();
        if(n<0||n>neon::capacity||speeds.size()!=n||phases.size()!=n||dirs.size()!=n||!std::isfinite(now))return out;
        for(int i=0;i<n;++i)if(shapes[i]<0||shapes[i]>22||!std::isfinite(speeds[i])||!std::isfinite(phases[i])||!std::isfinite(dirs[i]))return out;
        out.resize(n);
        auto *p=out.ptrw();
        for(int i=0;i<n;++i){auto v=neon::desired(shapes[i],speeds[i],phases[i],dirs[i],now);p[i]=Vector2(v.x,v.y);}
        return out;
    }
    PackedVector3Array neighbor_batch(const PackedVector2Array &positions,const PackedVector2Array &velocities,const PackedInt32Array &shapes,const PackedInt32Array &species,const PackedInt32Array &diets,const PackedInt32Array &flags,const PackedVector3Array &previous){
        PackedVector3Array out;
        int n=positions.size();
        if(n<0||n>neon::capacity||velocities.size()!=n||shapes.size()!=n||species.size()!=n||diets.size()!=n||flags.size()!=n||previous.size()!=n)return out;
        neon::Snapshot s;s.n=n;
        for(int i=0;i<n;++i){
            if(shapes[i]<0||shapes[i]>22||!positions[i].is_finite()||!velocities[i].is_finite())return out;
            s.x[i]=positions[i].x;s.y[i]=positions[i].y;s.vx[i]=velocities[i].x;s.vy[i]=velocities[i].y;
            s.shape[i]=shapes[i];s.species[i]=species[i];s.diet[i]=diets[i];s.flags[i]=flags[i];
        }
        out.resize(n);
        auto *p=out.ptrw();
        for(int i=0;i<n;++i){
            if(!(s.flags[i]&32)){p[i]=previous[i];continue;}
            auto v=neon::neighbors(s,i);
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
