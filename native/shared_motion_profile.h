#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>
#include <map>
#include <memory>
#include <mutex>
#include <utility>
namespace neon {
// Only immutable shape/speed coefficients are interned. Species IDs, motion,
// RNG and ecological indices never enter this process-wide weak registry.
struct MotionProfile {
    const int shape;
    const double speed;
};
class SharedMotionProfiles {
    using Key=std::pair<int,uint64_t>;
    inline static std::mutex mutex;
    inline static std::map<Key,std::weak_ptr<const MotionProfile>> entries;
    static uint64_t bits(double value) {
        uint64_t result;
        static_assert(sizeof(result)==sizeof(value));
        std::memcpy(&result,&value,sizeof(result));
        return result;
    }
public:
    static constexpr size_t limit=1024;
    static bool matches(const MotionProfile &p,int shape,double speed) {
        return p.shape==shape&&bits(p.speed)==bits(speed);
    }
    static std::shared_ptr<const MotionProfile> acquire(int shape,double speed) {
        if(shape<0||shape>25||!std::isfinite(speed))return {};
        std::lock_guard<std::mutex> lock(mutex);
        Key key{shape,bits(speed)};
        auto found=entries.find(key);
        if(found!=entries.end()) {
            if(auto current=found->second.lock())return current;
            entries.erase(found);
        }
        if(entries.size()>=limit) {
            for(auto it=entries.begin();it!=entries.end();) {
                if(it->second.expired())it=entries.erase(it);else ++it;
            }
        }
        // Full registry cannot grow without bound. Callers may compute with
        // the original scalar coefficients instead of interning.
        if(entries.size()>=limit)return {};
        auto profile=std::make_shared<const MotionProfile>(MotionProfile{shape,speed});
        entries.emplace(key,profile);
        return profile;
    }
};
}
