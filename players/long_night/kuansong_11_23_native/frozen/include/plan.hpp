#pragma once
#include "sampling.hpp"
namespace night {
struct Decision {
    int action=4,bestRel=0,topBlock=0;
    double chance=0,blockChance=0;
    array<double,4> value{};
    string reason;
};
struct Planner {
    const Pool& pool;
    const Record& rec;
    Ensemble& worlds;
    array<double,81> enemy{},exit{},coin{};
    vector<double> blockProb;
    double scale;
    Planner(const Pool& p,const Record& r,Ensemble& e):pool(p),rec(r),worlds(e),blockProb(p.n()),scale(0){
        for(auto& x:e.samples)scale+=x.weight;
        if(scale>0)scale=1./scale;
        for(auto& x:worlds.samples){
            double share=x.weight*scale;
            auto& w=worlds.states[x.state];int origin=w.pos[0];
            enemy[offset(origin,w.pos[1])]+=share;
            blockProb[x.layout.id[slot(origin)]]+=share;
            for(int pos=0;pos<81;++pos){
                const Tile& t=pool.tile(x.layout.id[slot(pos)],pos);
                if(t.ground==4)exit[offset(origin,pos)]+=share;
                if(t.item==1&&!((w.seen[0][slot(pos)]|w.seen[1][slot(pos)])&(1<<loc(pos))))coin[offset(origin,pos)]+=share;
            }
        }
    }
    Decision fallback()const{
        Decision result;
        if(rec.requests>=11){
            result.reason="当前行动已到移动预算，停步结束行动。";
            return result;
        }
        int hint=-1;
        for(auto& e:rec.events){
            if(e.kind==WALL)hint=e.arg;
            if((e.kind==MOVE && e.actor==0 && e.tone>=0)||(e.kind==ROUND && e.arg!=0))hint=-1;
        }
        vector<int> options;
        for(int d=0;d<4;++d)if(hint<0 || (hint&(1<<d)))options.push_back(d);
        if(options.empty())options={0,1,2,3};
        result.action=options[(rec.events.size()+rec.round)%options.size()];
        result.reason=hint<0?"轨迹尚未拼合且此处墙形未知，试走一步取得新的反馈。":"候选拼图不足，依本次位置仍适用的墙形试走一步。";
        return result;
    }
};
} // namespace night
