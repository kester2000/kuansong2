#pragma once
#include "tactics.hpp"
namespace night {
// Search a complete turn under a shared policy. Samples can choose different
// continuations only after their emitted terrain feedback differs.
struct RouteState {
    int id,node;
    uint64_t parityLo=0;
    uint32_t parityHi=0;
    bool odd(int p)const{return p<64 ? (parityLo>>p)&1 : (parityHi>>(p-64))&1;}
    void flip(int p){if(p<64)parityLo^=1ull<<p;else parityHi^=1u<<(p-64);}
};
struct EndSearch {
    const BeliefSearch& belief;
    vector<vector<unsigned char>> dist;
    array<double,5> value{};
    int horizon;
    static constexpr double stepDiscount=.973;
    double dec[13]{1};
    EndSearch(const BeliefSearch& b):belief(b),horizon(11-b.pl.rec.requests){
        for(int i=1;i<=12;++i)dec[i]=dec[i-1]*stepDiscount;
        for(auto& s:b.boards){
            int n=s.go.size();
            vector<vector<int>> rev(n);
            vector<int> fifo;
            vector<unsigned char> best(n,99);
            for(int i=0;i<n;++i){
                int p=s.position(i);
                if(s.board.ground[p]==4 || (b.pl.rec.round>1&&p==s.enemyPos)){
                    best[i]=0;fifo.push_back(i);
                }
                if(s.board.ground[p]==4)continue;
                for(int v:s.go[i])if(v>=0)rev[v].push_back(i);
            }
            for(size_t h=0;h<fifo.size();++h){
                int v=fifo[h];
                if(best[v]>=11 || (s.trap[v]&&best[v]!=0))continue;
                for(int u:rev[v])if(best[u]==99){best[u]=best[v]+1;fifo.push_back(u);}
            }
            dist.push_back(move(best));
        }
    }
    bool caught(const Scenario& s,int p)const{return belief.pl.rec.round>1&&p==s.enemyPos;}
    struct Option { vector<RouteState> groups[6];double done=0,bound=0,rank=0; };
    double search(const vector<RouteState>& row,int left,int depth){
        double stop=0;
        for(auto& x:row){auto& s=belief.boards[x.id];stop+=s.weight*caught(s,s.position(x.node));}
        if(!depth)value[4]=stop;
        if(left==0)return stop;
        array<Option,4> ops;
        for(auto x:row){
            const Scenario& s=belief.boards[x.id];
            const auto wt=s.weight;
            for(int d=0;d<4;++d){
                auto& op=ops[d];int next=s.go[x.node][d];
                if(next<0){if(caught(s,s.position(x.node)))op.done+=wt;continue;}
                int p=s.position(next);
                if(s.board.ground[p]==4){op.done+=wt;continue;}
                int tone=s.observed(next,x.node,x.odd(p));
                if(tone==TRAP||left==1){if(caught(s,p))op.done+=wt;continue;}
                RouteState dest=x;dest.node=next;
                if(s.nodes[x.node%s.baseCount].phase!=2)dest.flip(p);
                // Keep impossible-to-win samples: their observations are still possible,
                // but their zero payoff never changes what action maximizes the sum.
                int distance=dist[x.id][next];
                if(distance<=left-1){
                    op.bound+=wt*dec[distance];
                    op.rank+=wt*pow(.77,distance);
                    op.groups[tone].push_back(dest);
                }
            }
        }
        array<int,4> order={0,1,2,3};
        for(auto& op:ops){op.bound=stepDiscount*(op.done+op.bound);op.rank+=op.done;}
        stable_sort(order.begin(),order.end(),[&](int a,int b){return ops[a].rank>ops[b].rank;});
        double best=stop;
        int budget=depth==0?4:depth<2?3:depth<5?2:1;
        for(int k=0;k<budget;++k){
            int d=order[k];auto& op=ops[d];
            if(depth>0&&op.bound<=best+1e-9)continue;
            double result=op.done;
            for(auto& group:op.groups)if(!group.empty())result+=search(group,left-1,depth+1);
            result*=stepDiscount;
            if(!depth)value[d]=result;
            best=max(best,result);
        }
        return best;
    }
    void run(){
        vector<RouteState> row;for(int i=0;i<int(belief.boards.size());++i)row.push_back({i,belief.boards[i].start});
        search(row,horizon,0);
    }
};
inline double explorationScore(int n){
    constexpr int awards[]={4,4,4,3,3,3,2,2,2,1,1,1,1,1,1,1,1,1,1,1};
    return accumulate(awards,awards+min(20,n),0);
}
inline int score(const State& w,const Board& b,int actor){
    int tiles=0,blocks=0,coins=0;
    for(int s=0;s<9;++s){
        tiles+=sizeOf(w.scored[actor][s]);blocks+=2*(w.scored[actor][s]!=0);
        blocks+=3*bool(w.firstBlocks[actor]&(1<<s));
        for(int l=0;l<9;++l)if(b.item[place(s,l)]==1 && (w.claimed[actor][s]&(1<<l)))++coins;
    }
#ifdef KUANSONG_REFEREE_SCORE
    return tiles+w.firstCells[actor]+30*coins;
#else
    return int(explorationScore(tiles))+blocks+30*coins;
#endif
}
struct Controller {
    const Planner& pl;
    BeliefSearch belief;
    EndSearch finish;
    double lead=0,leadChance=0,attack=0;
    int goalDir=4;
    Controller(const Planner& p):pl(p),belief(p),finish(belief){}
    Decision choose(){
        auto tactical=belief.choose();
        if(belief.boards.empty()||pl.rec.requests>=11)return tactical;
        finish.run();
        for(auto& s:belief.boards){
            int diff=score(s.w,s.board,0)-score(s.w,s.board,1);
            lead+=s.weight*diff;leadChance+=s.weight*(diff>0);
        }
        auto& r=pl.rec;
        goalDir=max_element(finish.value.begin(),finish.value.end())-finish.value.begin();
        attack=finish.value[goalDir];
        // An idle rival must eventually move to overturn an exploration lead.
        bool idle=belief.enemyStayed && r.requests==0 && r.round>1;
        double visible=0,firstNoise=0;
        for(auto& s:belief.boards){visible+=s.weight*s.w.revealed.riskEstimate(s.origin,s.enemyPos);firstNoise+=s.weight*s.w.revealed.everSound;}
        if(idle && r.fromStart && leadChance>.96 && (r.pid==1||attack<.49)){
            tactical.action=4;tactical.reason="对手上一行动原地结束，计分候选多显示我方领先，停步保留优势并观察对手是否移动。";
        }else if(attack>.38 || (attack>(.30-.12*visible) && !idle && r.round>1)){
            double best=-1e9;
            for(int d=0;d<5;++d){
                double v=finish.value[d]+(d==4?0:clamp(tactical.value[d],-70.,100.)*.0013);
                if(v>best){best=v;tactical.action=d;}
            }
            tactical.reason=tactical.action==4?"重合候选集中，停在当前格尝试点杀。":"按本行动尚余步数，比较各条路线抵达目标或逃生舱的机会，选取成功机会较高的一步。";
        }else if(r.round==1 && r.pid==0 && r.requests>=(firstNoise>.5?1:3) && attack<.24){
            tactical.action=4;tactical.reason="首轮已留下短程轨迹并取得探索机会，收步避免继续向对手提供定位线索。";
        }else if(r.round==1&&r.pid==1&&!belief.enemyStayed&&attack<.30){
            tactical.action=4;tactical.reason="后手首轮暂时缺少直接逃生路线，收步减少对手在下一回合的定位依据。";
        }else if(r.round>=2 && r.requests>=2 && leadChance>.88 && attack<.13 && belief.enemyStayed){
            tactical.action=4;tactical.reason="可见轨迹支持探索领先，当前没有把握当轮结束比赛，收步等待新的声源。";
        }
        if(r.round>1 && r.fromStart && leadChance>.9 && r.requests==0 && finish.value[4]<.02 && attack<.16 && visible<.27){
            tactical.action=4;tactical.reason="探索与金币候选支持领先，当前轨迹较难定位，暂时停步观察对手。";
        }
        return tactical;
    }
};
} // namespace night
