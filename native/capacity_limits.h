#pragma once
namespace neon {
// Computational ceiling is NOT a certified world-population limit.
// Existing production worlds remain at 100 until SCALE-060 acceptance.
constexpr int initial_capacity=100;
constexpr int capacity=1000;
constexpr int initial_food_capacity=180;
constexpr int food_capacity_ceiling=1800;
constexpr int lineage_capacity=4096;
}
