#include "motion_kernel.h"
#include "life_numeric.h"
#include "resident_state.h"
#include "stock_state.h"
#include "entity_publication.h"
#include "identity_transactions.h"
#include "vital_state.h"
#include "material_state.h"
#include "material_transactions.h"
#include "lifecycle_transactions.h"
#include "water_state.h"
#include "resource_cycle.h"
#include <cassert>
#include <cstdio>
int main(){
  using namespace neon;
  // SCALE-010/011/012/014/016: independent numerical ceilings; no device support claim.
  for(int count:{100,200,300,500,1000}){
    Snapshot large;assert(large.ensure(count));large.n=count;
    for(int i=0;i<count;++i){large.x[i]=float(i*17%1280);large.y[i]=float(i*29%720);large.shape[i]=fish;large.species[i]=i%5;large.flags[i]=63;}
    NeighborIndex idx;idx.rebuild(large);
    for(int i=0;i<count;++i){
      auto full=neighbors(large,i,false),indexed=idx.solve(large,i);
      assert(full.flee==indexed.flee&&std::abs(full.v.x-indexed.v.x)<.001f&&std::abs(full.v.y-indexed.v.y)<.001f);
    }
    std::vector<std::string> names(count);std::vector<double> ages(count*4);
    for(int i=0;i<count;++i){names[i]="scale-"+std::to_string(i);ages[i*4]=1;ages[i*4+2]=100;ages[i*4+3]=1000;}
    ResidentState store;assert(store.sync(names.data(),ages.data(),count)>0);
    auto stable=store.handle(0),removed=store.handle(count-1);
    names.back()="new-member";assert(store.sync(names.data(),ages.data(),count)>0);
    assert(store.valid_handle(stable)&&!store.valid_handle(removed)&&store.valid_handle(store.handle(count-1)));
    assert(!large.ensure(capacity+1));
    std::vector<double> vital_rows(size_t(count)*4,50),published(size_t(count)*EntityPublication::width,0);
    VitalState vital_large;IdentityTransactions members;EntityPublication publication;EntityPublication::Delta delta;
    assert(vital_large.sync(names.data(),vital_rows.data(),count));
    assert(members.sync_members(names.data(),count)&&int(members.members.size())==count);
    assert(publication.commit(0,names.data(),published.data(),count,delta)&&int(delta.added.size())==count);
    std::vector<double> donors(size_t(count)*2,1),debits(size_t(count)*2);
    assert(birth_funding(donors.data(),count,count,debits.data()));
    double funded=0;for(double debit:debits)funded+=debit;
    assert(funded==count);
  }
  // Capacity boundaries including invalid direct calls and high-water reuse.
  for(int n:{0,1,99,100,101,200,500,999,1000}){
    Snapshot grown;assert(grown.ensure(n));grown.n=n;
    const auto bytes=grown.allocated_bytes();
    assert(grown.valid_size()&&!grown.ensure(-1)&&!grown.ensure(capacity+1));
    assert(grown.ensure(0)&&grown.allocated_bytes()==bytes);
    assert(!neighbors(grown,-1).flee&&!neighbors(grown,n).flee);
    std::array<int,capacity> ix{};std::array<uint8_t,capacity> th{};
    assert(!decode_exact_row(grown,nullptr,1,ix,th));
    assert(!decode_exact_row(grown,nullptr,-1,ix,th));
    grown.n=capacity+1;assert(!grown.valid_size()&&!neighbors(grown,0).flee);
    NeighborIndex index;index.rebuild(grown);assert(index.order.empty());
  }
  FoodIndex boundary;assert(boundary.ensure(FoodIndex::capacity_food));
  boundary.rebuild(FoodIndex::capacity_food);assert(boundary.n==FoodIndex::capacity_food);
  boundary.consume(-1);boundary.consume(FoodIndex::capacity_food);
  boundary.rebuild(FoodIndex::capacity_food+1);assert(boundary.n==0);
  boundary.kind[0]=-1;boundary.rebuild(1);assert(boundary.n==0);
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
  assert(f.ensure(FoodIndex::capacity_food));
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
  auto air=advance_air(100,0,10,2,1,true,true);
  assert(air.debt==90&&air.recovery==9);
  air=advance_air(599,5,10,2,1,true,false);
  assert(air.debt==600&&air.recovery==0);
  air=advance_air(5,0,10,2,1,false,true);
  assert(air.debt==0&&air.recovery==2);
  air=advance_air(5,2,10,2,1,false,false);
  assert(air.debt==6&&air.recovery==2);
  auto social=decay_social(0.1,-0.05,0.2);
  assert(social.familiarity==0&&social.affinity==0&&social.rivalry==0);
  social=decay_social(5,-1,2);
  assert(social.affinity==-0.9&&social.rivalry==1.75);
  assert(advance_remaining(0.5,1)==0&&advance_remaining(1e10,0.5)==9999999999.5);
  ResidentState residents;
  std::string ids[]={"a","b","c"};
  double rows[]={999,42,1000,10000, 2000,10,1000,10000, 10,0,1000,10000};
  auto revision=residents.sync(ids,rows,3);
  assert(revision>0&&residents.matches(revision));
  int a_slot=residents.order[0],b_slot=residents.order[1],c_slot=residents.order[2];
  double planned[18]{};
  assert(residents.plan(revision,1,planned)&&planned[0]==1000&&planned[6]==2001);
  std::string changed[]={"c","a","d"};
  auto next=residents.sync(changed,rows,3);
  assert(next>revision&&!residents.plan(revision,1,planned));
  assert(residents.order[0]==c_slot&&residents.order[1]==a_slot&&residents.order[2]==b_slot);
  std::string duplicate[]={"a","a"};
  assert(residents.sync(duplicate,rows,2)<0&&!residents.matches(next));
  auto recovered=residents.sync(changed,rows,3);
  assert(recovered>next&&residents.order[1]==a_slot);
  const auto committed=residents.advance(recovered,1,planned);
  assert(committed>recovered&&residents.dirty_base==recovered&&residents.dirty_count==3);
  assert(!residents.plan(recovered,1,planned));
  assert(residents.slots[residents.order[0]].age==1000);
  int32_t layout[]={residents.order[0],residents.order[1],residents.order[2]};
  double checkpoint[12]{};
  for(int i=0;i<3;++i){auto &slot=residents.slots[layout[i]];checkpoint[i*4]=slot.age;checkpoint[i*4+1]=slot.companion;checkpoint[i*4+2]=slot.maturity;checkpoint[i*4+3]=slot.lifespan;}
  int32_t invalid_layout[]={0,0,1};
  assert(residents.restore(changed,checkpoint,invalid_layout,3)<0&&residents.matches(committed));
  residents.clear();
  assert(!residents.plan(committed,1,planned));
  const auto restored=residents.restore(changed,checkpoint,layout,3);
  assert(restored>committed&&residents.order[0]==layout[0]);
  assert(residents.plan(restored,1,planned)&&planned[0]==1001);
  assert(residents.advance(restored,-1,planned)<0&&residents.matches(restored));
  auto condition=advance_condition(99.5,21.0,8|32);
  assert(condition.stress==100&&condition.resting&&condition.energy==21.65);
  condition=advance_condition(0.1,73.0,1|4|64);
  assert(condition.stress==0&&!condition.resting&&condition.energy==73.12);
  condition=advance_condition(10,50,32);
  assert(condition.stress==9.65&&!condition.resting&&condition.energy==49.68);
  condition=advance_condition(0.5,100,16);
  assert(condition.stress==0&&!condition.resting&&condition.energy==100);
  auto duel=territory_duel(40,40,5,50,97,20,100,3);
  assert(duel.winner==0&&duel.energy_a==0&&duel.energy_b==42&&duel.stress_a==100&&duel.stress_b==28&&duel.loser_health==1);
  duel=territory_duel(39,40,50,50,10,20,0.5,100);
  assert(duel.winner==1&&duel.loser_health==0.5);
  const double donor_rows[]={2,3,4,5};double debit[4]={-1,-1,-1,-1};
  assert(!birth_funding(donor_rows,2,15,debit)&&debit[0]==-1);
  assert(birth_funding(donor_rows,2,7,debit)&&debit[0]==2&&debit[1]==3&&debit[2]==2&&debit[3]==0);
  assert(birth_funding(donor_rows,2,14,debit)&&debit[0]+debit[1]+debit[2]+debit[3]==14);
  const double bad_donors[]={2,-1};
  assert(!birth_funding(bad_donors,1,1,debit));
  assert(recycle_request(1000.0,2.0)==3.0);
  assert(recycle_request(0.0,1.0)==0.0);
  StockState stock;
  const double stock_open[]={650,360,300,400,250,220};
  double receipt[2]{};
  assert(stock.sync(stock_open,6));
  assert(stock.commit(0,650,800,false,receipt)&&receipt[0]==650&&receipt[1]==0);
  assert(!stock.commit(0,650,1,false,receipt)&&stock.values[0]==0);
  assert(stock.commit(0,0,1200,true,receipt)&&receipt[0]==1000&&receipt[1]==1000);
  assert(stock.commit(0,1000,-1,false,receipt)&&receipt[0]==0&&receipt[1]==1000);
  const double invalid_stock[]={-1,360,300,400,250,220};
  assert(!stock.sync(invalid_stock,6)&&stock.values[0]==1000);
  stock.clear();assert(!stock.commit(0,1000,1,false,receipt));
  EntityPublication entities;
  EntityPublication::Delta delta;
  std::string initial_ids[]={"a","b"};
  double entity_input[]={1,2,3,4,100,90,0,82,999,1, 5,6,7,8,80,60,2,70,2000,2};
  assert(entities.commit(0,initial_ids,entity_input,2,delta)&&delta.added.size()==2&&delta.changed.size()==2);
  auto publication_revision=delta.revision;
  assert(entities.commit(publication_revision,initial_ids,entity_input,2,delta)&&delta.changed.empty());
  publication_revision=delta.revision;
  std::string next_ids[]={"b","c"};
  std::swap_ranges(entity_input,entity_input+10,entity_input+10);
  entity_input[10]=99;
  assert(entities.commit(publication_revision,next_ids,entity_input,2,delta));
  assert(delta.added.size()==1&&delta.added[0]=="c"&&delta.removed.size()==1&&delta.removed[0]=="a");
  assert(delta.changed.size()==1&&delta.changed[0]=="c"&&delta.values[0]==99);
  auto after=delta.revision;
  assert(!entities.commit(publication_revision,next_ids,entity_input,2,delta)&&entities.revision==after);
  entity_input[4]=101;
  assert(!entities.commit(after,next_ids,entity_input,2,delta)&&entities.state.at("b")[4]==80);
  assert(entities.clear()>after&&entities.state.empty());
  IdentityTransactions identity;
  std::string members[]={"first","second"};
  assert(identity.sync_members(members,2));
  assert(!identity.member_commit("first",true)&&identity.members.size()==2);
  assert(identity.member_commit("newborn",true)&&identity.members.count("newborn")==1);
  assert(identity.member_commit("first",false)&&!identity.member_commit("first",false));
  std::string sites[]={"cave","shell"},owners[]={"second",""};
  assert(identity.sync_owners(sites,owners,2));
  assert(!identity.owner_commit("cave","first","newborn")&&identity.owners.at("cave")=="second");
  assert(identity.owner_commit("cave","second","newborn")&&identity.owners.at("cave")=="newborn");
  assert(identity.owner_commit("cave","newborn","")&&identity.owner_commit("shell","","second"));
  assert(!identity.sync_owners(sites,owners,65)&&identity.owners.at("shell")=="second");
  identity.clear_members();identity.clear_owners();
  assert(!identity.member_commit("first",true)&&!identity.owner_commit("shell","second",""));
  VitalState vital;
  std::string vital_ids[]={"first","second"};
  double opening_vitals[]={100,90,0,82, 0.5,20,97,1};
  assert(vital.sync(vital_ids,opening_vitals,2));
  assert(vital.commit("first",1,90,0,-12,0)==78);
  assert(vital.commit("first",1,90,0,-12,0)<0&&vital.rows.at("first").vital[1]==78);
  assert(vital.commit("second",0,0.5,1,5,1)==0.5);
  assert(vital.commit("second",2,97,0,8,0)==100);
  assert(vital.commit("second",3,1,0,-8,0)==0);
  assert(vital.commit("second",0,0.5,1,5,0)==0);
  assert(vital.commit("second",0,0,2,1,0)==1);
  assert(vital.commit("second",0,1,3,101,0)<0);
  assert(vital.add("child",{100,90,0,82})&&!vital.add("child",{100,90,0,82}));
  assert(vital.remove("second")&&!vital.remove("second"));
  assert(vital.commit("second",0,1,0,2,0)<0);
  vital.clear();assert(vital.commit("first",1,78,0,1,0)<0);
  const double resident_rows[]={100,90,0,82, 10,20,1,2, 80,60,2,70, 50,60,3,4};
  assert(vital.sync(vital_ids,resident_rows,2,8));
  VitalState::Row motion{10,20,1,2},updated{11,22,1,2},actual{};
  assert(vital.motion_read("first",motion,actual)&&actual==motion);
  assert(vital.motion_commit("first",motion,updated));
  assert(!vital.motion_commit("first",motion,motion)&&vital.motion_read("first",updated,actual));
  assert(vital.commit("first",1,90,0,-4,0)==86&&vital.motion_read("first",updated,actual));
  VitalState::Row invalid{11,22,1,std::numeric_limits<double>::infinity()};
  assert(!vital.motion_commit("first",updated,invalid));
  assert(vital.remove("first")&&!vital.motion_read("first",updated,actual));
  ResidentState ages_native;
  std::string age_ids[]={"a","b"};
  double age_inputs[]={10,0,100,1000,20,0,100,1000};
  auto age_rev=ages_native.sync(age_ids,age_inputs,2);
  double age_out[12]{};
  auto advanced=ages_native.advance(age_rev,2,age_out);
  std::string new_age_ids[]={"b","c"},edits[]={"c"};
  double edit_rows[]={0,0,200,2000};
  auto reconciled=ages_native.reconcile(advanced,new_age_ids,2,edits,edit_rows,1);
  assert(reconciled>advanced&&ages_native.plan(reconciled,1,age_out)&&age_out[0]==23&&age_out[6]==1);
  assert(ages_native.reconcile(advanced,new_age_ids,2,edits,edit_rows,1)<0);
  assert(ages_native.reconcile(reconciled,age_ids,2,nullptr,nullptr,0)<0&&ages_native.matches(reconciled));
  MaterialState ledger_native;
  double ledger_rows[17]{};
  ledger_rows[14]=1000;
  assert(ledger_native.sync(ledger_rows,17));
  assert(ledger_native.add(15,0,2.5)==2.5&&ledger_native.add(15,0,1)<0);
  assert(ledger_native.add(16,0,1)==1&&ledger_native.values[14]==1000);
  assert(ledger_native.add(15,2.5,-1)<0&&ledger_native.values[15]==2.5);
  ledger_native.clear();assert(ledger_native.add(15,2.5,1)<0);
  const double phys_input[]={100,90,0,82, 10,20,1,2, 100,0,10,2,1,20};
  assert(vital.sync(vital_ids,phys_input,1,14));
  VitalState::Physiology phys_open{},phys_next{};
  assert(vital.phys_read("first",phys_open)&&phys_open[0]==100&&phys_open[5]==20);
  auto breath=advance_air(phys_open[0],phys_open[1],10,1,1,true,true);
  phys_next=phys_open;phys_next[0]=breath.debt;phys_next[1]=breath.recovery;
  assert(vital.phys_commit("first",phys_open,phys_next)&&!vital.phys_commit("first",phys_open,phys_next));
  assert(vital.phys_set("first",3,2,1.5)==1.5&&vital.phys_set("first",4,1,26)<0);
  double exported[14]{};
  assert(vital.export_rows(vital_ids,1,exported,14)&&exported[0]==10&&exported[4]==100&&exported[11]==1.5&&exported[13]==20);
  assert(!vital.export_rows(vital_ids,2,exported,14));
  vital.phys_clear();assert(!vital.phys_read("first",phys_open)&&vital.commit("first",1,90,0,-1,0)==89);
  assert(!vital.export_rows(vital_ids,1,exported,14)&&vital.export_rows(vital_ids,1,exported,8)&&exported[5]==89);
  VitalState nursing_vitals;
  MaterialState nursing_ledger;
  const double nursing_rows[]={100,90,0,82,0,0,10,4,0,20, 100,90,0,60,0,0,1,1,0,5};
  assert(nursing_vitals.sync(vital_ids,nursing_rows,2,10)&&nursing_ledger.sync(ledger_rows,17));
  const double nursing_open[]={10,4,1,1,0,0};
  double nursing_receipt[6]{};
  assert(!nursing_transfer(nursing_vitals,nursing_ledger,"first","second",nursing_open,5,2,nursing_receipt));
  assert(nursing_vitals.rows.at("first").physiology[3]==4&&nursing_ledger.values[1]==0);
  assert(nursing_transfer(nursing_vitals,nursing_ledger,"first","second",nursing_open,0.5,2,nursing_receipt));
  assert(nursing_receipt[0]==8.75&&nursing_receipt[1]==3.5&&nursing_receipt[2]==2&&nursing_receipt[3]==1.5&&nursing_receipt[4]==0.5&&nursing_receipt[5]==0.5);
  assert(!nursing_transfer(nursing_vitals,nursing_ledger,"first","second",nursing_open,0.5,2,nursing_receipt));
  assert(nursing_vitals.rows.at("first").physiology[3]+nursing_vitals.rows.at("second").physiology[3]==5&&nursing_ledger.values[1]==0.5&&nursing_ledger.values[2]==0.5);
  VitalState tx_v;MaterialState tx_m;
  const double tx_rows[]={100,90,0,82,0,0,1,4,2,20};
  assert(tx_v.sync(vital_ids,tx_rows,1,10)&&tx_m.sync(ledger_rows,17));
  VitalState::Physiology tx_open{};
  assert(tx_v.phys_read("first",tx_open));
  auto tx_ledger=tx_m.values;
  DigestionReceipt tx_receipt;
  assert(!digest_transaction(tx_v,tx_m,"first",tx_open,tx_ledger,21,true,tx_receipt));
  assert(digest_transaction(tx_v,tx_m,"first",tx_open,tx_ledger,21,false,tx_receipt));
  assert(tx_receipt.portion==0.25&&tx_receipt.gain==0.25&&tx_receipt.phys[3]==3&&tx_receipt.phys[5]==20.25);
  assert(tx_m.values[2]==1&&tx_m.values[9]==0.75&&tx_m.values[16]==1);
  assert(!digest_transaction(tx_v,tx_m,"first",tx_open,tx_ledger,21,false,tx_receipt));
  assert(!drain_transaction(tx_v,tx_m,"first",tx_open,tx_m.values,true));
  assert(drain_transaction(tx_v,tx_m,"first",tx_receipt.phys,tx_m.values,true));
  assert(tx_m.values[2]==4&&tx_m.values[5]==2&&tx_m.values[12]==5&&tx_m.values[16]==6);
  assert(tx_v.phys_read("first",tx_open)&&tx_open[2]==0&&tx_open[3]==0&&tx_open[4]==0);
  WaterState water_native;MaterialState water_ledger;
  const double layers[]={4,0.5,8,0.5};
  assert(water_native.sync(12,layers,2)&&water_ledger.sync(ledger_rows,17));
  auto water_open=water_ledger.values;double transferred=0;
  assert(water_native.transfer(water_ledger,12,0,100,true,false,water_open.data(),transferred));
  assert(transferred==100&&std::abs(water_native.total-13.4)<1e-12&&std::abs(water_native.mass[0]-5.4)<1e-12&&water_ledger.values[7]==100);
  assert(!water_native.transfer(water_ledger,12,0,100,true,false,water_open.data(),transferred));
  const auto advect_open=water_native.mass;
  const double advect_total=water_native.total;
  assert(water_native.advect(20,1)&&water_native.mass[0]<advect_open[0]);
  assert(water_native.advect(-20,1));
  for(int i=0;i<1000;++i)assert(water_native.advect(i%2?20:-20,0.1));
  assert(std::abs(water_native.mass[0]+water_native.mass[1]-advect_total)<1e-10&&water_native.total==advect_total);
  const auto advect_before_invalid=water_native.mass;
  assert(!water_native.advect(20,-1)&&water_native.mass==advect_before_invalid);
  const auto grid_before=water_native.spatial;
  const auto depth_before=water_native.mass;
  assert(water_native.advect_2d(20,0,1)&&water_native.spatial!=grid_before&&water_native.mass==depth_before);
  for(int i=0;i<1000;++i)assert(water_native.advect_2d(i%2?20:-20,i%2?5:-5,0.1));
  double grid_sum=0;
  for(int i=0;i<water_native.count;++i){double sum=0;for(double f:water_native.spatial[i]){assert(f>=0&&f<=1);sum+=f;}assert(std::abs(sum-1)<1e-8);grid_sum+=water_native.mass[i]*sum;}
  assert(std::abs(grid_sum-water_native.total)<1e-8);
  WaterState water_boundary;
  assert(water_boundary.sync(12,layers,2));
  const auto initial_mass=water_boundary.mass;
  assert(water_boundary.advect_shared(4.5,0,.25)&&water_boundary.boundary_direction==0);
  const auto first_budget=water_boundary.boundary_budget;
  assert(first_budget[0]>0&&first_budget[1]>0&&water_boundary.mass==initial_mass);
  assert(water_boundary.advect_shared(4.5,0,.25)&&water_boundary.boundary_budget[0]>first_budget[0]);
  for(int i=0;i<1000;++i)assert(water_boundary.advect_shared(4.5,0,.25));
  for(int i=0;i<water_boundary.count;++i)assert(water_boundary.boundary_budget[i]<=water_boundary.mass[i]*water_boundary.spatial[i][7]*.1);
  const auto saved_budget=water_boundary.boundary_budget;
  double bad_budget[]={-1,1};
  assert(!water_boundary.restore_boundary(0,bad_budget,2)&&water_boundary.boundary_budget==saved_budget);
  assert(water_boundary.advect_shared(-4.5,0,.25)&&water_boundary.boundary_direction==1);
  assert(water_boundary.advect_shared(0,0,.25)&&water_boundary.boundary_direction==-1&&water_boundary.boundary_budget[0]==0);
  assert(!water_boundary.advect_shared(4.5,0,-1)&&water_boundary.boundary_direction==-1);
  assert(water_boundary.total==12);
  auto invalid_grid=water_native.spatial;double invalid_weights[16]={};
  assert(!water_native.restore_spatial(invalid_weights,16)&&water_native.spatial==invalid_grid);
  const double total_before_mix=water_native.total;
  assert(water_native.mix(0.05)&&std::abs(water_native.mass[0]+water_native.mass[1]-total_before_mix)<1e-12);
  assert(water_native.transfer(water_ledger,total_before_mix,0,1e6,false,true,water_ledger.values.data(),transferred));
  assert(water_native.mass[0]==0&&std::abs(water_native.total-water_native.mass[1])<1e-12&&water_ledger.values[8]==transferred&&water_ledger.values[16]==transferred);
  VitalState env_v;MaterialState env_m;WaterState env_w;
  assert(env_v.sync(vital_ids,tx_rows,1,10)&&env_m.sync(ledger_rows,17)&&env_w.sync(12,layers,2));
  VitalState::Physiology env_open{};assert(env_v.phys_read("first",env_open));
  auto env_ledger=env_m.values;DigestionReceipt env_receipt;
  assert(!digest_water_transaction(env_v,env_m,env_w,"first",env_open,env_ledger,21,11,0,env_receipt));
  assert(env_v.rows.at("first").physiology==env_open&&env_m.values==env_ledger&&env_w.total==12);
  assert(digest_water_transaction(env_v,env_m,env_w,"first",env_open,env_ledger,21,12,0,env_receipt));
  assert(env_receipt.gain==0.25&&env_receipt.phys[3]==3);
  assert(std::abs(env_m.values[7]-0.15)<1e-12&&std::abs(env_m.values[9]-0.6)<1e-12&&std::abs(env_m.values[16]-0.85)<1e-12);
  assert(std::abs(env_w.total-(12+0.15*WaterState::scale))<1e-12);
  assert(!digest_water_transaction(env_v,env_m,env_w,"first",env_open,env_ledger,21,12,0,env_receipt));
  VitalState dirty_v;
  assert(dirty_v.sync(vital_ids,phys_input,1,14));
  auto dirty_base=dirty_v.dirty_reset();
  VitalState::DirtyDelta dirty;
  assert(dirty_v.dirty_collect(dirty_base,dirty)&&dirty.added.size()==1&&dirty.masks[0]==0x3fff);
  dirty_base=dirty.revision;
  assert(dirty_v.commit("first",1,90,0,-1,0)==89);
  assert(dirty_v.phys_set("first",3,2,1)==1);
  assert(dirty_v.dirty_collect(dirty_base,dirty)&&dirty.changed.size()==1&&dirty.masks[0]==((1<<5)|(1<<11)));
  assert(dirty.values[5]==89&&!dirty_v.dirty_collect(dirty_base,dirty));
  assert(dirty_v.dirty_collect(dirty.revision,dirty)&&dirty.changed.empty());
  assert(dirty_v.remove("first")&&dirty_v.dirty_collect(dirty.revision,dirty)&&dirty.removed.size()==1);
  VitalState birth_v;MaterialState birth_m;
  assert(birth_v.sync(vital_ids,nursing_rows,2,10)&&birth_m.sync(ledger_rows,17));
  const double birth_open[]={10,4,20,2,1,1,5,1};
  auto birth_ledger=birth_m.values;double birth_receipt[10]{};
  assert(!fund_birth_transaction(birth_v,birth_m,vital_ids,2,birth_open,birth_ledger,9,birth_receipt));
  assert(birth_v.rows.at("first").physiology[3]==4&&birth_m.values==birth_ledger);
  assert(fund_birth_transaction(birth_v,birth_m,vital_ids,2,birth_open,birth_ledger,7,birth_receipt));
  assert(birth_receipt[0]==4&&birth_receipt[1]==2&&birth_receipt[5]==1&&birth_receipt[6]==0);
  assert(birth_v.rows.at("first").physiology[5]==18&&birth_v.rows.at("second").physiology[3]==0);
  assert(birth_m.values[2]==5&&birth_m.values[16]==5);
  assert(!fund_birth_transaction(birth_v,birth_m,vital_ids,2,birth_open,birth_ledger,7,birth_receipt));
  VitalState lifecycle_v;MaterialState lifecycle_m;IdentityTransactions lifecycle_i;
  assert(lifecycle_v.sync(vital_ids,nursing_rows,2,10)&&lifecycle_m.sync(ledger_rows,17)&&lifecycle_i.sync_members(vital_ids,2));
  auto lifecycle_open=lifecycle_m.values;
  VitalState::Physiology child_phys{0,0,0,0,0,7};
  double lifecycle_receipt[10]{};
  assert(!birth_register_transaction(lifecycle_v,lifecycle_m,lifecycle_i,"child",{100,90,0,82},nullptr,child_phys,vital_ids,2,birth_open,lifecycle_open,9,lifecycle_receipt));
  assert(lifecycle_v.rows.size()==2&&lifecycle_i.members.size()==2&&lifecycle_m.values==lifecycle_open);
  assert(!birth_register_transaction(lifecycle_v,lifecycle_m,lifecycle_i,"first",{100,90,0,82},nullptr,child_phys,vital_ids,2,birth_open,lifecycle_open,7,lifecycle_receipt));
  assert(birth_register_transaction(lifecycle_v,lifecycle_m,lifecycle_i,"child",{100,90,0,82},nullptr,child_phys,vital_ids,2,birth_open,lifecycle_open,7,lifecycle_receipt));
  assert(lifecycle_v.rows.size()==3&&lifecycle_i.members.count("child")==1&&lifecycle_m.values[2]==5);
  assert(!death_remove_transaction(lifecycle_v,lifecycle_m,lifecycle_i,"child",child_phys,lifecycle_open,7,false));
  auto death_open=lifecycle_m.values;
  assert(death_remove_transaction(lifecycle_v,lifecycle_m,lifecycle_i,"child",child_phys,death_open,7,false));
  assert(lifecycle_v.rows.size()==2&&!lifecycle_i.members.count("child")&&lifecycle_m.values[13]==7&&lifecycle_m.values[15]==7);
  assert(!death_remove_transaction(lifecycle_v,lifecycle_m,lifecycle_i,"child",child_phys,lifecycle_m.values,7,false));
  StockState cycle_s;WaterState cycle_w;MaterialState cycle_m;
  assert(cycle_s.sync(stock_open,6)&&cycle_w.sync(12,layers,2)&&cycle_m.sync(ledger_rows,17));
  auto cycle_open=cycle_s.values;auto cycle_ledger=cycle_m.values;
  auto sum_stocks=[](const StockState &s){double result=0;for(double x:s.values)result+=x;return result;};
  const double cycle_total=sum_stocks(cycle_s)+cycle_w.total/WaterState::scale;
  ResourceCycleReceipt cycle_receipt;
  assert(!resource_cycle(cycle_s,cycle_w,cycle_m,cycle_open,11,cycle_ledger,0.5,0.6,1,1,1,false,0,1,cycle_receipt));
  assert(cycle_s.values==cycle_open&&cycle_w.total==12&&cycle_m.values==cycle_ledger);
  assert(resource_cycle(cycle_s,cycle_w,cycle_m,cycle_open,12,cycle_ledger,0.5,0.6,1,1,1,false,0,1,cycle_receipt));
  assert(cycle_receipt.grown>0&&cycle_receipt.recycled>0);
  assert(std::abs(sum_stocks(cycle_s)+cycle_w.total/WaterState::scale+cycle_m.values[16]-cycle_total)<1e-9);
  assert(std::abs(cycle_w.mass[0]+cycle_w.mass[1]-cycle_w.total)<1e-9);
  assert(!resource_cycle(cycle_s,cycle_w,cycle_m,cycle_open,12,cycle_ledger,0.5,0.6,1,1,1,false,0,1,cycle_receipt));
  for(int i=0;i<26;++i){auto v=desired(i,80,2,1,4);assert(std::isfinite(v.x)&&std::isfinite(v.y));}
  assert(desired(coral,80,2,1,4).x==0);
  std::puts("native scalar/SIMD kernel: PASS");
}
