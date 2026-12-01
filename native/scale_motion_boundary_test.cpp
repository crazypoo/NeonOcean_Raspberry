#include "motion_kernel.h"
#include <cassert>
#include <cstdio>
int main(){
    using namespace neon;
    Snapshot s;
    FoodIndex f;
    for(int n:{0,1,99,100,101,200,300,500,999,1000}){
        assert(s.ensure(n));s.n=n;
        for(int i=0;i<n;++i){s.x[i]=float(i*17%1280);s.y[i]=float(i*29%720);s.shape[i]=fish;s.species[i]=i%5;s.flags[i]=63;}
        NeighborIndex index;index.rebuild(s);
        for(int i=0;i<n;++i){
            const auto full=neighbors(s,i,false),indexed=index.solve(s,i);
            assert(full.flee==indexed.flee&&std::abs(full.v.x-indexed.v.x)<.001f&&std::abs(full.v.y-indexed.v.y)<.001f);
        }
        const auto bytes=s.allocated_bytes();
        assert(s.valid_size()&&!s.ensure(-1)&&!s.ensure(capacity+1));
        assert(s.ensure(0)&&s.allocated_bytes()==bytes);
        assert(!neighbors(s,-1).flee&&!neighbors(s,n).flee);
        std::array<int,capacity> ix{};std::array<uint8_t,capacity> th{};
        assert(!decode_exact_row(s,nullptr,1,ix,th));
        assert(!decode_exact_row(s,nullptr,-1,ix,th));
        assert(f.ensure(std::min(n*2,FoodIndex::capacity_food)));
        const int count=std::min(n*2,FoodIndex::capacity_food);
        for(int j=0;j<count;++j){f.pos[j]={float(j*73%1280),float(j*97%720)};f.kind[j]=j%5;f.used[j]=j%7==0;}
        f.rebuild(count);assert(f.n==count);
        for(int i=0;i<100;++i)for(int mask=1;mask<32;++mask){V p{float(i*47%1280),float(i*23%720)};assert(f.nearest(p,mask,true)==f.nearest(p,mask,false));}
        std::printf("%d entities motion=%zu food=%zu neighbor=%zu\n",n,bytes,f.allocated_bytes(),index.order.capacity()*sizeof(int));
    }
    s.n=capacity+1;assert(!s.valid_size()&&!neighbors(s,0).flee);
    NeighborIndex index;index.rebuild(s);assert(index.order.empty());
    f.consume(-1);f.consume(FoodIndex::capacity_food);f.rebuild(FoodIndex::capacity_food+1);assert(f.n==0);
    f.kind[0]=-1;f.rebuild(1);assert(f.n==0);
}
