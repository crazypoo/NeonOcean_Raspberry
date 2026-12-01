#include "shared_motion_profile.h"
#include "motion_kernel.h"
#include <cassert>
#include <limits>
#include <type_traits>
#include <vector>
#include <thread>
int main() {
    using P=neon::SharedMotionProfiles;
    auto a=P::acquire(neon::fish,42),b=P::acquire(neon::fish,42),c=P::acquire(neon::fish,43);
    assert(a&&a==b&&c&&a!=c);
    static_assert(std::is_const_v<std::remove_reference_t<decltype(a->speed)>>);
    assert(!P::acquire(-1,42)&&!P::acquire(0,std::numeric_limits<double>::infinity()));
    auto pos=P::acquire(0,0.0),neg=P::acquire(0,-0.0);
    assert(pos&&neg&&pos!=neg&&!P::matches(*pos,0,-0.0));
    auto v=neon::desired(a->shape,a->speed,.5,1,12);
    auto baseline=neon::desired(neon::fish,42,.5,1,12);
    assert(v.x==baseline.x&&v.y==baseline.y);
    std::vector<std::shared_ptr<const neon::MotionProfile>> held;
    for(size_t i=0;i<P::limit;++i) {
        auto next=P::acquire(1,10000.0+i);
        if(next)held.push_back(next);
    }
    assert(held.size()+4==P::limit);
    assert(!P::acquire(2,9999));
    held.clear();
    assert(P::acquire(2,9999));
    assert(a==P::acquire(neon::fish,42));
    std::vector<std::thread> workers;
    for(int i=0;i<8;++i)workers.emplace_back([&]{for(int j=0;j<10000;++j)assert(P::acquire(neon::fish,42)==a);});
    for(auto &t:workers)t.join();
}
