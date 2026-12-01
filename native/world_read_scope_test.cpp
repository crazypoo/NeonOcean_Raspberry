#include "world_read_scope.h"
#include <cassert>
#include <type_traits>
static_assert(!std::is_copy_constructible_v<neon::WorldReadScope>);
int main() {
    neon::WorldReadScope a,b;
    assert(!a.accepts(0));
    auto x=a.renew(),y=b.renew();
    assert(x>0&&y>x&&a.accepts(x)&&b.accepts(y));
    assert(!a.accepts(y)&&!b.accepts(x));
    auto z=a.renew();
    assert(z>y&&!a.accepts(x)&&a.accepts(z)&&b.accepts(y));
    neon::WorldReadScope replacement;
    auto w=replacement.renew();
    assert(w>z&&!replacement.accepts(z)&&!replacement.accepts(x));
}
