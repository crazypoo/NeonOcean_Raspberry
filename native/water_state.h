#pragma once
#include "material_transactions.h"
namespace neon {
// Dissolved nutrient index and its depth partition are one pool.
struct WaterState {
    static constexpr int limit=8;
    static constexpr double scale=0.014;
    double total=0;
    int count=0;
    bool ready=false;
    std::array<double,limit> mass{},fraction{};
    static constexpr int columns=8;
    using Horizontal=std::array<double,columns>;
    std::array<Horizontal,limit> spatial{};
    // -2: legacy/absent, -1: explicitly empty, 0: right, 1: left.
    // Opportunity is a scheduling limit, not another mass pool.
    int boundary_direction=-2;
    std::array<double,limit> boundary_budget{};
    void reset_boundary(bool absent=false){boundary_direction=absent?-2:-1;boundary_budget.fill(0);}
    bool restore_boundary(int direction,const double *amounts,int n){
        if(direction< -2||direction>1||(direction<0?n!=0:(count<=0||n!=count||!amounts)))return false;
        std::array<double,limit> next{};
        for(int i=0;i<n;++i){
            if(!std::isfinite(amounts[i])||amounts[i]<0||amounts[i]>10)return false;
            next[i]=amounts[i];
        }
        boundary_direction=direction;boundary_budget=next;return true;
    }
    static Horizontal uniform(){Horizontal out{};out.fill(1.0/columns);return out;}
    // Fractions partition the existing layer mass; not an additional pool.
    bool restore_spatial(const double *values,int n){
        if(n!=count*columns||(n&&!values))return false;
        auto candidate=spatial;
        for(int i=0;i<count;++i){
            double sum=0;
            for(int x=0;x<columns;++x){double v=values[i*columns+x];if(!std::isfinite(v)||v<0||v>1)return false;candidate[i][x]=v;sum+=v;}
            if(std::abs(sum-1.0)>1e-8)return false;
        }
        spatial=candidate;return true;
    }
    bool sync(double opening,const double *rows,int n){
        if(!std::isfinite(opening)||opening<0||opening>100||n<0||n>limit)return false;
        std::array<double,limit> values{},parts{};
        double sum=0;
        for(int i=0;i<n;++i){
            const double a=rows[i*2],f=rows[i*2+1];
            if(!std::isfinite(a)||a<0||!std::isfinite(f)||f<=0||f>1)return false;
            values[i]=a;parts[i]=f;sum+=a;
        }
        if(n&&std::abs(sum-opening)>0.0001)return false;
        total=opening;count=n;mass=values;fraction=parts;ready=true;
        for(auto &row:spatial)row=uniform();
        reset_boundary();
        if(n==0)reset_boundary(true);
        return true;
    }
    bool mix(double rate){
        if(!ready||!std::isfinite(rate))return false;
        auto next=mass;auto weights=spatial;
        for(int i=0;i+1<count;++i){
            double flux=(next[i]/fraction[i]-next[i+1]/fraction[i+1])*std::min(fraction[i],fraction[i+1])*std::clamp(rate,0.0,0.1);
            if(!std::isfinite(flux))return false;
            flux=std::clamp(flux,-next[i+1],next[i]);
            const int from=flux>=0?i:i+1,to=flux>=0?i+1:i;
            const double moved=std::abs(flux);
            if(moved>0){const double closing=next[to]+moved;
                for(int x=0;x<columns;++x)weights[to][x]=(weights[to][x]*next[to]+weights[from][x]*moved)/closing;}
            next[i]-=flux;next[i+1]+=flux;
        }
        spatial=weights;mass=next;return true;
    }
    // Adjacent simultaneous advection of the canonical pool, closed boundaries.
    bool advect(double velocity,double dt){return advect_2d(0,velocity,dt);}
    bool advect_2d(double vx,double vy,double dt){
        if(!ready||!std::isfinite(vx)||!std::isfinite(vy)||!std::isfinite(dt)||dt<0)return false;
        const double fx=std::clamp(std::abs(vx)*dt/320.0,0.0,0.1);
        const double fy=std::clamp(std::abs(vy)*dt/240.0,0.0,0.1);
        if(!std::isfinite(fx)||!std::isfinite(fy))return false;
        auto xweights=spatial;
        for(int i=0;i<count;++i)for(int x=0;x+1<columns;++x){
            const int from=vx>=0?x:x+1,to=vx>=0?x+1:x;
            const double flux=spatial[i][from]*fx;
            xweights[i][from]-=flux;xweights[i][to]+=flux;
        }
        auto next=mass;std::array<Horizontal,limit> cell_mass{};
        for(int i=0;i<count;++i)for(int x=0;x<columns;++x)cell_mass[i][x]=mass[i]*xweights[i][x];
        double before=0,after=0;
        for(int i=0;i<count;++i){if(!std::isfinite(mass[i])||mass[i]<0)return false;before+=mass[i];}
        for(int i=0;i+1<count;++i){
            const int from=vy>=0?i:i+1,to=vy>=0?i+1:i;
            const double flux=mass[from]*fy;
            next[from]-=flux;next[to]+=flux;
            for(int x=0;x<columns;++x){double part=flux*xweights[from][x];cell_mass[from][x]-=part;cell_mass[to][x]+=part;}
        }
        auto weights=xweights;
        for(int i=0;i<count;++i){
            if(!std::isfinite(next[i])||next[i]<0)return false;
            double sum=0;
            for(double &v:cell_mass[i]){if(!std::isfinite(v)||v< -1e-10)return false;v=std::max(0.0,v);sum+=v;}
            if(std::abs(sum-next[i])>1e-8*std::max(1.0,next[i]))return false;
            if(sum>0)for(int x=0;x<columns;++x)weights[i][x]=cell_mass[i][x]/sum;
            else weights[i]=uniform();
            after+=next[i];
        }
        if(std::abs(after-before)>1e-7*std::max(1.0,before))return false;
        spatial=weights;mass=next;return true;
    }
    bool advect_shared(double vx,double vy,double dt){
        if(!ready||count<=0||!std::isfinite(vx)||!std::isfinite(vy)||!std::isfinite(dt)||dt<=0){
            reset_boundary();return false;
        }
        const int direction=vx>0?0:vx<0?1:-1;
        const int cell=direction==0?columns-1:0;
        const double portion=std::min(0.1,std::min(std::abs(vx),4.5)*dt/320.0);
        std::array<double,limit> added{};
        if(direction>=0)for(int i=0;i<count;++i)added[i]=mass[i]*spatial[i][cell]*portion;
        if(!advect_2d(vx,vy,dt)){reset_boundary();return false;}
        if(direction<0){reset_boundary();return true;}
        auto prior=boundary_budget;
        const bool same=boundary_direction==direction;
        reset_boundary();boundary_direction=direction;
        for(int i=0;i<count;++i)
            boundary_budget[i]=std::min(std::min(10.0,mass[i]*spatial[i][cell]*0.1),(same?prior[i]:0.0)+added[i]);
        return true;
    }
    bool transfer(MaterialState &ledger,double expected,int index,double requested,bool deposit,bool external,const double *opening,double &applied){
        if(!ready||!ledger.ready||total!=expected||!std::isfinite(requested)||requested<0||index< -1||index>=count||(count>0&&index<0))return false;
        for(int i=0;i<17;++i)if(ledger.values[i]!=opening[i])return false;
        auto next=mass;auto counters=ledger.values;
        double actual=0,closing=total;
        if(deposit){
            actual=std::min(requested,std::max(0.0,100-total)/scale);
            closing=std::min(100.0,total+actual*scale);
            if(index>=0)next[index]+=actual*scale;
            counters[7]+=actual;counters[11]+=requested-actual;counters[16]+=requested-actual;
        }else{
            actual=std::min(requested,total/scale);
            if(index>=0){const double take=std::min(next[index],actual*scale);next[index]-=take;actual=take/scale;}
            closing=std::max(0.0,total-actual*scale);
            counters[8]+=actual;if(external)counters[16]+=actual;
        }
        for(double x:counters)if(!std::isfinite(x)||x<0)return false;
        for(int i=0;i<count;++i)if(!std::isfinite(next[i])||next[i]<0)return false;
        total=closing;mass=next;ledger.values=counters;applied=actual;return true;
    }
};
// Stage bounded water/counter candidates before committing the resident.
// Preserve original ledger addition order, including mineral overflow.
inline bool digest_water_transaction(VitalState &v,MaterialState &m,WaterState &w,const std::string &id,
 const VitalState::Physiology &before,const std::array<double,17> &expected,double target,double nutrients,int layer,DigestionReceipt &receipt){
    VitalState::Physiology actual{};
    if(!m.ready||m.values!=expected||!v.phys_read(id,actual)||actual!=before||!std::isfinite(target)||target<0||!w.ready||w.total!=nutrients)return false;
    const double portion=std::min(before[2],0.25);
    const double used=before[2]>0?before[3]*portion/before[2]:before[3];
    const double gain=std::min(std::max(0.0,target-before[5]),std::max(0.0,used)*0.25);
    const double rest=used-gain;
    auto after=before;after[2]-=portion;after[3]=std::max(0.0,before[3]-used);after[5]+=gain;
    if(!VitalState::valid_phys(after))return false;
    auto next_m=m;auto next_w=w;
    next_m.values[2]+=used;next_m.values[16]+=gain;
    const double mineral=rest*0.2;
    double accepted=0;
    if(!next_w.transfer(next_m,nutrients,layer,mineral,true,false,next_m.values.data(),accepted))return false;
    next_m.values[9]+=rest*0.8;next_m.values[16]+=rest*0.8;
    for(double x:next_m.values)if(!std::isfinite(x)||x<0)return false;
    if(!v.phys_commit(id,before,after))return false;
    m=next_m;w=next_w;receipt={portion,gain,mineral,after};return true;
}
}
