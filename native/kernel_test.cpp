#include "motion_kernel.h"
#include <cassert>
#include <cstdio>
int main(){
  using namespace neon;
  Snapshot s;s.n=100;
  for(int i=0;i<s.n;++i){s.x[i]=float(i*17%190);s.y[i]=float(i*29%230);s.vx[i]=float(i%13);s.vy[i]=float(i%7);s.shape[i]=i%26;s.species[i]=i%5;s.diet[i]=0x3ffffff;s.flags[i]=63;}
  for(int i=0;i<s.n;++i){
    auto a=neighbors(s,i,false),b=neighbors(s,i,true);
    assert(a.flee==b.flee);assert(std::abs(a.v.x-b.v.x)<.001f);assert(std::abs(a.v.y-b.v.y)<.001f);
  }
  for(int i=0;i<26;++i){auto v=desired(i,80,2,1,4);assert(std::isfinite(v.x)&&std::isfinite(v.y));}
  assert(desired(coral,80,2,1,4).x==0);
  std::puts("native scalar/SIMD kernel: PASS");
}
