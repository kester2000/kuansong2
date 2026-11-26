#pragma once
#include "ambush.hpp"
namespace night {
struct ScoutNode {
    int id,node;
    int visited[3]{-1,-1,-1};
    bool madeSound=false;
};
struct Scout {
    Ambush& policy;
    const BeliefSearch& belief;
    const Record& r;
    int otherMoves=0;
    bool comparedWetStop=false;
    bool searched=false;
    array<double,5> choices{};
    Scout(Ambush& policy):policy(policy),belief(policy.duel.base.belief),r(belief.pl.rec){
        for(auto& e:r.events)if(e.kind==MOVE&&e.actor&&e.tone>=0)++otherMoves;
    }
    double search(const vector<ScoutNode>& row,int depth,int limit){
        double best=0;
        if(limit<=0)return 0;
        for(int d=0;d<4;++d){
            vector<ScoutNode> groups[6];double total=0,hit=0;double masks[16]{};
            for(auto x:row){
                auto& s=belief.boards[x.id];double wt=s.weight;int v=s.go[x.node][d];
                int p=s.position(x.node);
                if(v<0){
                    int h=0;
                    for(int k=0;k<4;++k)if(Pool::pass(s.board.edge[p][k],true))h|=1<<k;
                    masks[h]+=wt;hit+=wt;total-=wt*.012;continue;
                }
                int q=s.position(v);bool virtualStep=s.nodes[x.node%s.baseCount].phase==2;
                if(s.board.ground[q]==4){total+=wt;continue;}
                bool repeats=false;
                for(int j=0;j<depth;++j)if(x.visited[j]==q)repeats=true;
                int t=s.observed(v,x.node);
                bool sounded=t==GRASS||t==WET||t==BERRY;
                bool disclosed=sounded && x.madeSound && (r.heart!=1 || (r.requests+depth)%3!=0);
                int z=slot(q),bit=1<<loc(q);
                int before=score(s.w,s.board,0)-score(s.w,s.board,1);
                // An early lead obliges an idle rival to explore. The next extra
                // square matters far less once we already hold that advantage.
                double reward=0;
                if(!virtualStep&&!repeats&&!(s.w.scored[0][z]&bit))reward+=before<6?.075:.024;
#ifdef KUANSONG_REFEREE_SCORE
                if(!virtualStep&&!repeats&&!((s.w.scored[0][z]|s.w.scored[1][z])&bit))reward+=.023;
#else
                if(!virtualStep&&!s.w.scored[0][z]&&!repeats)reward+=.023;
#endif
                if(!virtualStep&&!repeats && s.board.item[q]==1 && !((s.w.seen[0][z]|s.w.seen[1][z])&bit))reward+=.22;
                reward-=.015+.012*(r.requests+depth);
                if(sounded)reward-=disclosed?.30:.065;
                if(r.pid==1&&otherMoves>=3)reward-=.035;
                if(repeats)reward-=.018;
                total+=wt*reward;
                if(t==TRAP||limit==1)continue;
                x.visited[depth]=virtualStep?-1:q;x.node=v;x.madeSound|=sounded;
                groups[t].push_back(x);
            }
            double bits=0;for(double n:masks)if(n>0)bits-=n*log2(n/hit);
            total+=.08*bits;
            for(auto& group:groups)if(!group.empty())total+=.88*search(group,depth+1,limit-1);
            if(!depth)choices[d]=total;
            best=max(best,total);
        }
        return best;
    }
    Decision adjust(Decision res){
        auto& base=policy.duel.base;
        if(r.round!=1||r.requests>=11||base.belief.boards.empty())return res;
        if(base.attack>.34)return res;
        if(r.pid==1 && otherMoves>=4 && base.attack<.24){
            res.action=4;res.reason="先手已公开较长轨迹，后手首轮收步，把线索留到解除捕捉保护后使用。";return res;
        }
        vector<ScoutNode> row;
        for(size_t i=0;i<belief.boards.size();++i){
            auto& s=belief.boards[i];ScoutNode x{int(i),s.start};x.madeSound=s.w.revealed.everSound;row.push_back(x);
        }
        int horizon=min(3,11-r.requests);
        search(row,0,horizon);
        searched=true;
        double threshold=.012;
        if(r.pid==1&&otherMoves>0)threshold+=.035;
        if(r.requests>=2)threshold+=.08*(r.requests-1);
        choices[4]=threshold;
        // A splash can leave us at water or inside a portal. Both the decision
        // to stay and the four continuation policies must value the handover.
        if(r.requests && policy.duel.compared && belief.pl.worlds.valid){
            for(auto it=r.events.rbegin();it!=r.events.rend();++it){
                if(it->kind==ROUND || it->kind==ENDTURN)break;
                if(it->kind!=MOVE || it->actor!=0)continue;
                if(it->tone==WET){
                    comparedWetStop=true;
                    const auto& values=policy.duel.continuation;
                    res.action=max_element(values.begin(),values.end())-values.begin();
                    res.reason="按当前水洼与传送门候选比较五个动作，计入交权、后续探索、声音暴露与逃生机会。";
                    return res;
                }
                break;
            }
        }
        int choice=max_element(choices.begin(),choices.end())-choices.begin();
        if(!r.requests && r.pid==1 && base.belief.enemyStayed && choice==4)
            choice=max_element(choices.begin(),choices.begin()+4)-choices.begin();
        if(choice==4 && r.requests && res.action!=4 && policy.blocked[res.action]>.65 && policy.gainBits[res.action]>.9)
            return res;
        res.action=choice;
        res.reason=choice==4?"首轮再走一步的探索收益有限，收步并减少公开轨迹。":"首轮比较各方向的探索分、发声机会及撞墙后可能得到的私有提示，试探这一侧。";
        return res;
    }
};
} // namespace night
