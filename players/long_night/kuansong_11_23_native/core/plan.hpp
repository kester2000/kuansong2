#pragma once
#include "sampling.hpp"
#include <set>
#include <tuple>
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
    // Use the full compatible state domains to prove a route. Samples only
    // nominate exit candidates. Each edge must remain passable in every state.
    pair<string,bool> confirmedRoute(int turnBudget=12)const{
        const int remaining=turnBudget-rec.requests;
        if(remaining<1 || !rec.fromStart || rec.recovery || worlds.pruned ||
           !worlds.valid || worlds.states.empty())return {};
        const auto& states=worlds.states;
        if(any_of(states.begin(),states.end(),[](const State& w){return w.phase[0]!=0;}))return {};
        const int enemyRel=offset(states.front().pos[0],states.front().pos[1]);
        const bool capture=rec.round>1 && enemyRel!=0 && all_of(states.begin(),states.end(),[&](const State& w){
            return w.phase[1]==0 && offset(w.pos[0],w.pos[1])==enemyRel;
        });
        bitset<81> exits;
        for(int p=1;p<81;++p)if(exit[p]>1-1e-8 && all_of(states.begin(),states.end(),[&](const State& w){
            const int q=coord(w.pos[0]/9+p/9,w.pos[0]%9+p%9);
            bool certain=true;
            each(w.domain[slot(q)],[&](int b){certain &= pool.tile(b,q).ground==4;});
            return certain;
        }))exits.set(p);
        if(!capture && exits.none())return {};
        bool encounteredButton=false;
        // Prefer a proof with no intermediate switches. If that fails, retain
        // visited button parity as well as position and hedge momentum.
        for(bool switches:{false,true}){
            if(switches && !encounteredButton)break;
            struct Route {int position,last;string moves;vector<int> toggled;};
            vector<Route> queue{{0,rec.dash,{},{}}};
            set<tuple<int,int,vector<int>>> seen{{0,rec.dash,{}}};
            int checked=0;
            for(size_t i=0;i<queue.size();++i){
                const auto [p,last,moves,toggled]=queue[i];
                if(int(moves.length()/3)>=remaining)continue;
                for(int d=0;d<4;++d){
                    const int dest=step(p,d);
                    if(!switches && seen.contains({dest,d,{}}))continue;
                    const bool goal=exits[dest] || (capture && dest==enemyRel);
                    bool button=false;
                    // The second search can have many door configurations. On
                    // exhaustion fall back to a fresh single-step decision.
                    if(switches && checked>32000)return {};
                    if(!all_of(states.begin(),states.end(),[&](const State& w){
                        ++checked;
                        const auto absolute=[&](int q){return coord(w.pos[0]/9+q/9,w.pos[0]%9+q%9);};
                        const int from=absolute(p),to=step(from,d);
                        State blocked=w;
                        for(int q:toggled){
                            const int pressed=absolute(q);
                            blocked.parity[slot(pressed)]^=1<<loc(pressed);
                        }
                        if(pool.constrainEdge(blocked,from,d,last==d,false) || (!goal && w.pos[1]==to))return false;
                        bool safe=true;
                        each(w.domain[slot(to)],[&](int b){
                            const auto& tile=pool.tile(b,to);
                            button|=tile.item==2;
                            // A trap or a previously entered heat source may end the turn
                            // on arrival. That is sufficient at the target, but never in transit.
                            safe &= tile.ground!=3 && tile.ground!=7 &&
                                (goal || (tile.ground!=4 && tile.ground!=5 && tile.ground!=6));
                        });
                        return safe;
                    }))continue;
                    string next=moves+labels[d];
                    if(goal)return {next,exits[dest]};
                    auto parity=toggled;
                    if(button){
                        encounteredButton=true;
                        if(!switches)continue;
                        auto at=lower_bound(parity.begin(),parity.end(),dest);
                        if(at==parity.end() || *at!=dest)parity.insert(at,dest);
                        else parity.erase(at);
                    }
                    if(seen.emplace(dest,d,parity).second)queue.push_back({dest,d,move(next),move(parity)});
                }
            }
        }
        return {};
    }
    // A wall at the target can end a point-capture in the same group command.
    // Test every possible layout after the walked tiles (including a final button).
    string captureEndingWall(const string& route,int turnBudget=12)const{
        const int moves=int(route.size()/3);
        if(!moves || rec.requests+moves>=turnBudget)return {};
        array<bool,4> canEnd{true,true,true,true};
        for(const auto& w:worlds.states){
            State after=w;
            int p=w.pos[0],last=-1;
            for(int i=0;i<moves;++i){
                const auto symbol=route.substr(i*3,3);
                const auto it=find(labels.begin(),labels.begin()+4,symbol);
                if(it==labels.begin()+4)return {};
                last=int(it-labels.begin());p=step(p,last);after.parity[slot(p)]^=1u<<loc(p);
            }
            if(p!=w.pos[1])return {};
            for(int d=0;d<4;++d)if(canEnd[d]){
                State mayPass=after;
                if(pool.constrainEdge(mayPass,p,d,d==last,true))canEnd[d]=false;
            }
            if(none_of(canEnd.begin(),canEnd.end(),[](bool b){return b;}))return {};
        }
        for(int d=0;d<4;++d)if(canEnd[d]&&!worlds.states.empty())return labels[d];
        return {};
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
