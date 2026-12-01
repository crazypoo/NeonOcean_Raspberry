#include "native_world_state.h"
#include <cassert>
#include <type_traits>
static_assert(!std::is_copy_constructible_v<neon::NativeWorldState>);
static_assert(!std::is_copy_assignable_v<neon::NativeWorldState>);
static_assert(std::is_move_assignable_v<neon::NativeWorldState>);
int main(){
  neon::NativeWorldState world;
  using J=neon::WorldJournal;
  J::Masks masks{};
  double env[]={90,95,24,35,.7,.8};
  double stocks[]={650,360,300,400,250,220};
  double ledger[17]{};
  double layers[]={4,.5,8,.5};
  {neon::NativeWorldState::NumericFence f(world);assert(world.environment.sync(env,6)&&world.stocks.sync(stocks,6)&&world.material.sync(ledger,17)&&world.water.sync(12,layers,2));}
  auto initial=world.journal.revision;
  assert(initial==1&&world.journal.since(-1,masks)&&masks==J::full);
  {neon::NativeWorldState::NumericFence f(world);assert(world.environment.commit(2,24,-1)==-1);assert(std::isnan(world.environment.commit(0,90,101)));}
  auto second=world.journal.revision;
  assert(second==initial+1&&world.journal.since(initial,masks)&&masks[J::Environment]==4&&masks[J::Material]==0);
  {neon::NativeWorldState::NumericFence f(world);double transferred=0;assert(world.water.transfer(world.material,12,0,100,true,false,world.material.values.data(),transferred));double out[2]{};assert(world.stocks.commit(0,650,10,false,out));}
  auto third=world.journal.revision;
  assert(third==second+1&&world.journal.since(second,masks)&&masks[J::Water]==5&&masks[J::Material]==128&&masks[J::Stock]==1);
  assert(world.journal.since(initial,masks)&&masks[J::Environment]==4&&masks[J::Water]==5);
  assert(world.journal.since(third,masks)&&masks==J::Masks{});
  {neon::NativeWorldState::NumericFence f(world);assert(std::isnan(world.environment.commit(0,89,80)));}
  assert(world.journal.revision==third);
  world.journal.mark(J::Age,3);assert(world.journal.since(third,masks)&&masks[J::Age]==3);
  auto graph_base=world.journal.revision;
  world.journal.mark(J::Graph,3);
  assert(world.journal.since(graph_base,masks)&&masks[J::Graph]==3);
  assert(world.journal.since(graph_base,masks)&&masks[J::Graph]==3);
  assert(!world.journal.since(world.journal.revision+1,masks));
  // A second native numeric owner must not alter the first owner's revision or pools.
  neon::NativeWorldState background;
  const auto front_revision=world.journal.revision;
  const auto front_environment=world.environment.values;
  const auto front_stocks=world.stocks.values;
  const auto front_water=world.water.total;
  const auto front_material=world.material.values;
  {neon::NativeWorldState::NumericFence f(background);assert(background.environment.sync(env,6)&&background.stocks.sync(stocks,6)&&background.material.sync(ledger,17)&&background.water.sync(12,layers,2));}
  {neon::NativeWorldState::NumericFence f(background);assert(background.environment.commit(0,90,80)==80);double out[2]{};assert(background.stocks.commit(0,650,11,false,out));}
  assert(world.journal.revision==front_revision&&world.environment.values==front_environment&&world.stocks.values==front_stocks&&world.water.total==front_water&&world.material.values==front_material);
  assert(background.environment.values[0]==80&&background.journal.revision==2);
}
