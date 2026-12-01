#pragma once
#include <cstdint>
namespace neon {
// Computational ceiling is NOT a certified world-population limit.
// Existing production worlds remain at 100 until SCALE-060 acceptance.
constexpr int initial_capacity=100;
constexpr int release_residents=100;
constexpr int capacity=1000;
constexpr int initial_food_capacity=180;
constexpr int food_capacity_ceiling=1800;
constexpr int lineage_capacity=4096;
// Grow only to bounded geometric buckets. High-water storage is reused.
constexpr int scale_bucket(int requested,int initial,int maximum){
    if(requested<0||requested>maximum||initial<=0||initial>maximum)return -1;
    int size=initial;
    while(size<requested)size=size>maximum/2?maximum:size*2;
    return size;
}
// Overflow-safe release admission; zero new members is allowed for reservation transfer.
constexpr bool scale_admits(int64_t residents,int64_t reserved,int64_t lineage,int64_t new_members){
    return residents>=0&&residents<=release_residents&&reserved>=0&&reserved<=release_residents&&
        lineage>=0&&lineage<=lineage_capacity&&new_members>=0&&new_members<=release_residents&&
        residents+reserved+new_members<=release_residents&&lineage+reserved+new_members<=lineage_capacity;
}
}
