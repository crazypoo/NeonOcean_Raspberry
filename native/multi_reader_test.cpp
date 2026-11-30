#include "native_world_state.h"
#include <cassert>
int main(){
    using namespace neon;
    VitalState v;const std::string ids[]={"a","b"};
    const double rows[]={100,90,0,82,1,2,3,4,0,0,10,4,2,40,100,90,0,82,5,6,7,8,0,0,1,1,0,5};
    assert(v.sync(ids,rows,2,14));
    VitalState::DirtyDelta a,b;bool reset=false;
    assert(v.changes_since(-1,a,reset,14)&&reset&&a.changed.size()==2&&a.values.size()==28);
    const auto base=a.revision;
    assert(v.commit("a",1,90,0,-1,0)==89);
    assert(v.changes_since(base,a,reset)&&!reset&&a.masks[0]==32&&a.values[5]==89);
    assert(v.dirty_collect(v.dirty_revision,b)); // destructive legacy read
    assert(v.changes_since(base,b,reset)&&b.revision==a.revision&&b.masks==a.masks);
    assert(v.remove("a"));
    assert(v.changes_since(a.revision,b,reset)&&b.removed.size()==1&&b.removed[0]=="a");
    auto rev=b.revision;
    assert(v.changes_since(rev,b,reset)&&b.changed.empty()&&b.removed.empty());
    assert(v.changes_since(base,b,reset)&&b.removed.size()==1);
    ResidentState age;double init[]={10,0,20,100,10,0,20,100};
    auto ar=age.sync(ids,init,2);ResidentState::AgeChanges age_a,age_b;
    assert(age.changes_since(-1,age_a)&&age_a.reset&&age_a.ids.size()==2);
    double plan[12]{};assert(age.advance(ar,1,plan)>ar);
    assert(age.changes_since(ar,age_a)&&!age_a.reset&&age_a.masks[0]==3);
    assert(age.changes_since(ar,age_b)&&age_a.values==age_b.values);
    assert(age.changes_since(age_a.revision,age_b)&&age_b.ids.empty());
}
