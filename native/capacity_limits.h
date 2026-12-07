#pragma once
#include <cctype>
#include <cstdint>
#include <cstdlib>
namespace neon {
// Computational ceiling is NOT a certified world-population limit.
// Existing launches remain at 100 unless an explicit SCALE profile is set.
constexpr int initial_capacity=100;
constexpr int release_residents=100;
constexpr int capacity=1000;
constexpr int initial_food_capacity=180;
constexpr int food_capacity_ceiling=1800;
constexpr int lineage_capacity=4096;
// Keep the normal ABI at 100 while allowing the same bounded SCALE profiles
// selected by the Godot owner.  Invalid or unsupported environment values
// fail closed to the release limit.
inline int runtime_limit(){
    const char *raw=std::getenv("NEONOCEAN_SCALE_POPULATION");
    if(!raw||!*raw)return release_residents;
    char *end=nullptr;long requested=std::strtol(raw,&end,10);
    if(end==raw)return release_residents;
    while(*end!='\0'&&std::isspace(static_cast<unsigned char>(*end)))++end;
    if(*end!='\0')return release_residents;
    if(requested==100)return release_residents;
    if(requested==200||requested==300||requested==500||requested==1000){
        const long limit=requested+20;
        return int(limit>capacity?capacity:limit);
    }
    return release_residents;
}
constexpr bool is_runtime_limit(int limit){
    return limit==release_residents||limit==220||limit==320||limit==520||limit==capacity;
}
// Grow only to bounded geometric buckets. High-water storage is reused.
constexpr int scale_bucket(int requested,int initial,int maximum){
    if(requested<0||requested>maximum||initial<=0||initial>maximum)return -1;
    int size=initial;
    while(size<requested)size=size>maximum/2?maximum:size*2;
    return size;
}
// Overflow-safe release admission; zero new members is allowed for reservation transfer.
constexpr bool scale_admits(int64_t residents,int64_t reserved,int64_t lineage,int64_t new_members,int64_t limit=release_residents){
    return limit>=1&&limit<=capacity&&residents>=0&&residents<=limit&&reserved>=0&&reserved<=limit&&
        lineage>=0&&lineage<=lineage_capacity&&new_members>=0&&new_members<=limit&&
        residents+reserved+new_members<=limit&&lineage+reserved+new_members<=lineage_capacity;
}
}
