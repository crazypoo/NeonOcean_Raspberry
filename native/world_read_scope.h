#pragma once
#include <atomic>
#include <cstdint>
#include <limits>
namespace neon {
// Process-wide uniqueness allocator only. No world state is shared.
// A binding generation cannot be copied or reused by another kernel.
class WorldReadScope {
    inline static std::atomic<int64_t> sequence{0};
    int64_t generation=0;
public:
    WorldReadScope()=default;
    WorldReadScope(const WorldReadScope&)=delete;
    WorldReadScope& operator=(const WorldReadScope&)=delete;
    int64_t renew() {
        auto previous=sequence.load(std::memory_order_relaxed);
        while(previous<std::numeric_limits<int64_t>::max()) {
            if(sequence.compare_exchange_weak(previous,previous+1,std::memory_order_relaxed)) {
                generation=previous+1;
                return generation;
            }
        }
        generation=0;
        return 0;
    }
    bool accepts(int64_t value) const {return generation>0&&value==generation;}
};
}
