#include "capacity_limits.h"
#include <cassert>
#include <cstdint>
#include <cstdlib>
#include <limits>
int main(){
    using namespace neon;
    assert(is_runtime_limit(100));
    assert(is_runtime_limit(220));
    assert(is_runtime_limit(320));
    assert(is_runtime_limit(520));
    assert(is_runtime_limit(1000));
    assert(!is_runtime_limit(200));
    assert(!is_runtime_limit(240));
    unsetenv("NEONOCEAN_SCALE_POPULATION");
    assert(runtime_limit()==release_residents);
    setenv("NEONOCEAN_SCALE_POPULATION","200",1);
    assert(runtime_limit()==220);
    setenv("NEONOCEAN_SCALE_POPULATION","500 ",1);
    assert(runtime_limit()==520);
    setenv("NEONOCEAN_SCALE_POPULATION","240",1);
    assert(runtime_limit()==release_residents);
    unsetenv("NEONOCEAN_SCALE_POPULATION");
    assert(scale_admits(99,1,99,0));
    assert(!scale_admits(99,1,99,1));
    assert(scale_admits(99,0,99,1));
    assert(!scale_admits(100,0,100,1));
    assert(!scale_admits(90,0,4096,1));
    assert(scale_admits(90,0,4096,0));
    assert(!scale_admits(90,1,4096,0));
    assert(!scale_admits(-1,0,0,1));
    assert(!scale_admits(std::numeric_limits<int64_t>::max(),1,1,1));
    for(int live=0;live<=release_residents;++live)
      for(int reserved=0;reserved<=release_residents;++reserved)
        for(int add=0;add<=release_residents;++add)
          assert(scale_admits(live,reserved,live,add)==(live+reserved+add<=release_residents));
}
