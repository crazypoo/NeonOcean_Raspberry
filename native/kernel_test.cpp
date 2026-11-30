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
  // Dense, sparse, negative-coordinate and duplicate-position fixtures.
  for(int fixture=0;fixture<4;++fixture){
    for(int i=0;i<s.n;++i){
      s.x[i]=fixture==0?float(i*17%190):fixture==1?float(i*71%2400-640):fixture==2?float(i%9*165-660):0.f;
      s.y[i]=fixture==0?float(i*29%230):fixture==1?float(i*53%720):fixture==2?float(i%5*165):0.f;
      s.flags[i]=i%7==0?0:63;
    }
    NeighborIndex index;index.rebuild(s);
    for(int i=0;i<s.n;++i){
      auto a=neighbors(s,i,false),b=index.solve(s,i);
      assert(a.flee==b.flee);assert(std::abs(a.v.x-b.v.x)<.001f);assert(std::abs(a.v.y-b.v.y)<.001f);
    }
  }
  // Shape mask grants no rights when an authoritative exact row is supplied.
  Snapshot e{};e.n=3;
  e.x[0]=0;e.x[1]=20;e.x[2]=-20;
  e.shape[0]=fish;e.shape[1]=shark;e.shape[2]=shark;
  e.species[0]=1;e.species[1]=2;e.species[2]=3;
  e.flags[0]=24;e.flags[1]=3;e.flags[2]=3;
  e.diet[1]=0;e.diet[2]=1u<<fish;
  std::array<int,capacity> indices{};
  std::array<uint8_t,capacity> threats{};
  const int32_t entries[]={3,4};
  assert(decode_exact_row(e,entries,2,indices,threats));
  auto exact=neighbors(e,0,false,indices.data(),2,threats.data());
  assert(exact.flee&&exact.v.x<0);
  const int32_t malformed[]={3,2};
  assert(!decode_exact_row(e,malformed,2,indices,threats));
  const int32_t bad_slot[]={6};
  assert(!decode_exact_row(e,bad_slot,1,indices,threats));
  assert(decode_exact_row(e,nullptr,0,indices,threats));
  assert(!neighbors(e,0,false,indices.data(),0,threats.data()).flee);
  FoodIndex f{};
  f.pos[0]={20,0};f.pos[1]={-20,0};f.pos[2]={1,0};f.pos[3]={260,0};
  f.kind[0]=f.kind[1]=f.kind[3]=0;f.kind[2]=1;
  f.rebuild(4);
  assert(f.nearest({0,0},1,true)==0&&f.nearest({0,0},1,false)==0);
  f.consume(0);
  assert(f.nearest({0,0},1,true)==1&&f.nearest({0,0},1,false)==1);
  f.consume(1);
  assert(f.nearest({0,0},1,true)==-1&&f.nearest({0,0},1,false)==-1);
  assert(f.nearest({0,0},2,true)==2);
  for(int i=0;i<FoodIndex::capacity_food;++i){
      f.pos[i]={float(i*73%1280),float(i*97%720)};f.kind[i]=i%5;f.used[i]=i%7==0;
  }
  f.rebuild(FoodIndex::capacity_food);
  for(int i=0;i<100;++i)for(int mask=1;mask<32;++mask){
      V query{float(i*47%1280),float(i*23%720)};
      assert(f.nearest(query,mask,true)==f.nearest(query,mask,false));
  }
  auto a=advance_age(999,42,1000,10000,1);
  assert(a.age==1000&&a.companion==43&&a.previous_growth==3&&a.stage==1&&a.growth==1&&!a.old);
  a=advance_age(7999,1e12,1000,10000,1);
  assert(a.age==8000&&a.companion==1e12&&a.stage==2&&a.growth==2&&!a.old);
  a=advance_age(9999999999.5,0,1000,1e10,.5);
  assert(a.age==1e10&&a.old&&a.stage==2);
  for(int i=0;i<26;++i){auto v=desired(i,80,2,1,4);assert(std::isfinite(v.x)&&std::isfinite(v.y));}
  assert(desired(coral,80,2,1,4).x==0);
  std::puts("native scalar/SIMD kernel: PASS");
}
