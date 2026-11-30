#pragma once
#include "pursuit.hpp"
#ifdef KUANSONG_PUBLIC_CATALOG_207
#include "public_catalog.hpp"
#endif
namespace night {
// Continuation value after handing over the turn. Works in estimated win probability.
// Estimates of the opponent's knowledge derive from the public trace in this hypothesis.
struct ContestMap {
    const Scenario& s;
    const Record& r;
    int margin,opponentExit=99,baseTiles=0;
    double riskExit=0,knowledge=0;
    float terminal[81]{},ifHeard[81]{};
#ifdef KUANSONG_ARCHIPELAGO
    bitset<81> bearingsAt[81];
#endif
    vector<array<float,12>> guide;
#ifdef KUANSONG_PUBLIC_CATALOG_207
    Disclosure listener;
    const Disclosure& publicHistory()const{return listener;}
    ContestMap(const Scenario& s,const Record& rec,const bitset<81>& offsets):
        s(s),r(rec),margin(score(s.w,s.board,0)-score(s.w,s.board,1)),listener(s.w.revealed){
        listener.possible=offsets;
#else
    const Disclosure& publicHistory()const{return s.w.revealed;}
    ContestMap(const Scenario& s,const Record& rec):s(s),r(rec),margin(score(s.w,s.board,0)-score(s.w,s.board,1)){
#endif
        for(int k=0;k<9;++k)baseTiles+=sizeOf(s.w.scored[0][k]);
        int exit=0;for(int p=0;p<81;++p)if(s.board.ground[p]==4)exit=p;
        opponentExit=s.enemyDistance[exit];
        double seenExit=sizeOf(s.w.seen[1][slot(exit)])/9.;
        knowledge=(1-exp(-.09*s.w.revealed.observed[1]));
        if(opponentExit<12)riskExit=(.20+.63*sqrt(seenExit)+.10*knowledge)*exp(-.12*(opponentExit-1));
        for(int p=0;p<81;++p){
            terminal[p]=estimate(p,false,margin);ifHeard[p]=estimate(p,true,margin);
#ifdef KUANSONG_ARCHIPELAGO
            if(archipelago::bearing){
                auto compatible=publicHistory();
                compatible.sound(p,s.enemyPos);
                bearingsAt[p]=compatible.possible;
            }
#endif
        }
        guide.resize(s.go.size());
        for(int left=0;left<12;++left)for(int i=0;i<int(s.go.size());++i){
            int p=s.position(i);
            float best=terminal[p];
            if((r.round>1&&p==s.enemyPos)||s.board.ground[p]==4)best=.995f;
            else if(left)for(int to:s.go[i])if(to>=0){
                int q=s.position(to);float v=s.trap[to]?terminal[q]:guide[to][left-1];
                if(r.round>1&&q==s.enemyPos)v=.995f;
                best=max(best,float(v*.964));
            }
            guide[i][left]=best;
        }
    }
    float estimate(int p,bool heard,int lead)const{
        double pin=publicHistory().riskEstimate(p,s.enemyPos,heard);
        int distance=s.enemyDistance[p];
        double reach=distance>11?.025:exp(-(.125-.040*knowledge)*distance);
        double danger=(.10+.87*pin)*reach;
        if(r.pid==0&&r.round==1)danger=0;
        if(r.pid==1&&r.round==20)return lead>0?.996f:lead<0?.004f:.5f;
        double scoreFactor=tanh(lead/20.);
        double patient=.20+min(.18,.010*r.round);
        double behind=.49+patient*scoreFactor;
        return clamp(float((1-danger)*(1-riskExit)*behind),.008f,.979f);
    }
};
struct Walker {
    int id,node;
    uint64_t lo=0;unsigned hi=0;unsigned blocks=0;
    int bonus=0,newTiles=0;
    bool noise=false,emitted=false;
#ifdef KUANSONG_ARCHIPELAGO
    bitset<81> listenerOffsets;
#endif
#ifdef KUANSONG_PUBLIC_EDGES_207
    int lastPublicDirection=-1;
#endif
    uint64_t oddLo=0;unsigned oddHi=0;
    bool odd(int p)const{return p<64?bool((oddLo>>p)&1):bool((oddHi>>(p-64))&1);}
    bool saw(int p)const{return p<64?bool((lo>>p)&1):bool((hi>>(p-64))&1);}
    void mark(int p){if(p<64)lo|=1ull<<p;else hi|=1u<<(p-64);}
};
struct MatchSearch {
    BeliefSearch& belief;
    const Record& rec;
    vector<ContestMap> maps;
    array<double,5> value{};
    int totalDepth;
    MatchSearch(BeliefSearch& b):belief(b),rec(b.pl.rec),totalDepth(11-rec.requests){
        maps.reserve(b.boards.size());
#ifdef KUANSONG_PUBLIC_CATALOG_207
        PublicCatalog catalogue(b.pl.pool);
        map<const State*,bitset<81>> cache;
        for(const auto& scenario:b.boards){
            auto [it,inserted]=cache.try_emplace(&scenario.w);
            if(inserted)it->second=catalogue.offsets(scenario.w.revealed);
            maps.emplace_back(scenario,rec,it->second);
        }
#else
        for(const auto& s:b.boards)maps.emplace_back(s,rec);
#endif
    }
    float stop(const Walker& x,bool immediate=true)const{
        auto& m=maps[x.id];auto& s=m.s;int p=s.position(x.node);
        if(p==s.enemyPos && rec.round>1)return 1;
        if(p==s.enemyPos && rec.round==1)return .50+.12*tanh((m.margin+x.bonus)*.05);
        int lead=m.margin+x.bonus;
        if(rec.pid==1&&rec.round==20)return lead>0?.999:lead<0?.001:.5;
        if(immediate&&x.bonus==0&&belief.enemyStayed&&rec.pid==1&&!rec.requests&&rec.fromStart)return lead>0?1:lead<0?0:.5;
        float base=x.noise?m.ifHeard[p]:m.terminal[p];
#ifdef KUANSONG_ARCHIPELAGO
        bool disclosed=x.noise;
#ifdef KUANSONG_PUBLIC_EDGES_207
        disclosed=disclosed || x.listenerOffsets!=m.publicHistory().possible;
#endif
        if(archipelago::bearing && disclosed){
            // Retain every emitted bearing at its actual source, even after walking
            // to a silent square. An additional identical bearing gives no new clue.
            double before=max(size_t(1),m.publicHistory().possible.count());
            double after=max(size_t(1),x.listenerOffsets.count());
            double reach=exp(-.13*s.enemyDistance[p]);
            double exposure=reach*(1/sqrt(after)-1/sqrt(before));
            base=m.terminal[p]-.18*archipelago::bearing*exposure;
        }
#endif
        double scoreChange=.20*(tanh(lead/20.)-tanh(m.margin/20.));
        return clamp(float(base+scoreChange),.005f,.985f);
    }
    struct Choice {
        double terminal=0,rank=0,prior=0;
        vector<Walker> subset[6];
    };
    double evaluate(const vector<Walker>& row,int left,int depth){
        double best=0;
        for(auto& x:row)best+=maps[x.id].s.weight*stop(x,depth==0);
        if(depth==0)value[4]=best;
        if(!left)return best;
        array<Choice,4> options;
        for(auto x:row){
            auto& m=maps[x.id];auto& s=m.s;
            double wt=s.weight;
            for(int d=0;d<4;++d){
                auto& a=options[d];int next=s.go[x.node][d];
#ifdef KUANSONG_PUBLIC_EDGES_207
                Walker nextWalker=x;
                const int origin=s.position(x.node);
                if(!s.nodes[x.node%s.baseCount].phase && s.board.edge[origin][d]<3)
                    s.w.revealed.filterEdges(nextWalker.listenerOffsets,0,origin,d,x.lastPublicDirection==d,next<0);
                nextWalker.lastPublicDirection=d;
#endif
                if(next<0){
                    double hint=.010/(1+.22*s.w.revealed.observed[0]);
                    if(rec.requests==0&&depth==0)hint=0;
#ifdef KUANSONG_PUBLIC_EDGES_207
                    a.terminal+=wt*(stop(nextWalker,false)+hint);continue;
#else
                    a.terminal+=wt*(stop(x,false)+hint);continue;
#endif
                }
                int q=s.position(next);
                if(s.board.ground[q]==4){a.terminal+=wt;continue;}
#ifdef KUANSONG_PUBLIC_EDGES_207
                Walker y=nextWalker;
#else
                Walker y=x;
#endif
                y.node=next;
                bool land=s.nodes[x.node%s.baseCount].phase!=2;
                int tone=s.observed(next,x.node,x.odd(q));
                if(land){
                    if(q<64)y.oddLo^=1ull<<q;else y.oddHi^=1u<<(q-64);
                    if(!x.saw(q)){
                        int sqbit=1<<loc(q),z=slot(q);
                        if(s.board.item[q]==1 && !((s.w.seen[0][z]|s.w.seen[1][z])&sqbit))y.bonus+=30;
                        if(!s.nodes[x.node%s.baseCount].phase && !(s.w.scored[0][z]&sqbit)){
#ifdef KUANSONG_REFEREE_SCORE
                            y.bonus+=1+!(s.w.scored[1][z]&sqbit);
#else
                            y.bonus+=int(explorationScore(m.baseTiles+y.newTiles+1)-explorationScore(m.baseTiles+y.newTiles));
                            ++y.newTiles;
                            if(!s.w.scored[0][z]&&!(y.blocks&(1<<z)))y.bonus+=s.w.scored[1][z]?2:5;
#endif
                        }
                        y.blocks|=1<<z;y.mark(q);
                    }
                    if(tone==GRASS||tone==WET||tone==BERRY){
                        // A first unmasked sound is public but does not disclose a bearing.
                        if((s.w.revealed.everSound || x.emitted) && (rec.heart!=1 || (rec.requests+depth)%3!=0)){
                            y.noise=true;
#ifdef KUANSONG_ARCHIPELAGO
                            if(archipelago::bearing)y.listenerOffsets &= m.bearingsAt[q];
#endif
                        }
                        y.emitted=true;
                    }
                }
                if(tone==TRAP || left==1){a.terminal+=wt*stop(y,false);continue;}
                a.subset[tone].push_back(y);
                a.rank+=wt*m.guide[next][left-1];
                a.prior+=wt*(stop(y,false)-.002);
                // Slight preference for short paths and for a fresh private observation.
                a.terminal+=wt*((x.saw(q)?-.0025:.001)-.002);
            }
        }
        array<int,4> order={0,1,2,3};
        for(auto& a:options)a.rank+=a.terminal+.08*a.prior;
        stable_sort(order.begin(),order.end(),[&](int a,int b){return options[a].rank>options[b].rank;});
        int budget=depth==0?4:depth==1?3:depth==2?2:1;
        for(int k=0;k<budget;++k){
            int d=order[k];auto& a=options[d];double result=a.terminal;
            for(auto& sub:a.subset)if(!sub.empty())result+=evaluate(sub,left-1,depth+1);
            if(depth==0)value[d]=result;
            best=max(best,result);
        }
        return best;
    }
    void run(){
        vector<Walker> row;for(int i=0;i<int(maps.size());++i)row.push_back({i,maps[i].s.start});
#ifdef KUANSONG_ARCHIPELAGO
        for(auto& x:row)x.listenerOffsets=maps[x.id].publicHistory().possible;
#endif
#ifdef KUANSONG_PUBLIC_EDGES_207
        for(auto& x:row)x.lastPublicDirection=rec.dash;
#endif
        evaluate(row,totalDepth,0);
    }
};
struct DuelPolicy {
    Controller base;
    static constexpr double finishWeight=.18,priorWeight=.022;
    array<double,5> objective{},continuation{};
    bool compared=false;
    Decision controllerChoice;
    explicit DuelPolicy(const Planner& pl):base(pl){}
    Decision choose(){
        Decision res=controllerChoice=base.choose();
        const auto& pl=base.pl;const auto& r=pl.rec;
        if(base.belief.boards.empty()||r.requests>=11)return res;
        if(base.attack>.765 || (r.fromStart&&r.round>1&&r.pid==1 && base.belief.enemyStayed && !r.requests&&base.leadChance>.97))return res;
        MatchSearch contest(base.belief);contest.run();
        continuation=contest.value;compared=true;
        int priorAction=res.action;
        for(int d=0;d<5;++d){
            objective[d]=contest.value[d]+finishWeight*base.finish.value[d];
            if(d==priorAction)objective[d]+=priorWeight;
        }
        int best=max_element(objective.begin(),objective.end())-objective.begin();
        if(r.round==1 && r.pid==0 && r.requests>=2 && base.attack<.21){
            if(objective[best]-objective[4]<.22)best=4;
        }
        if(r.round==1 && r.pid==1 && !base.belief.enemyStayed && base.attack<.24){
            if(objective[best]-objective[4]<.16)best=4;
        }
        if(r.round>1 && !r.requests && r.fromStart && base.leadChance>.95&&base.belief.enemyStayed && base.attack<.50){
            if(objective[best]-objective[4]<.24)best=4;
        }
        if(best!=priorAction){
            if(best==4)res.reason=pl.enemy[0]>.20?"停止位置有目标重合候选，收步尝试点杀。":"继续移动的得分机会有限，选择停步以控制下回合被追上的风险。";
            else res.reason="比较本轮的捕捉、逃生和探索机会，也计入交出行动后对手可能走到的位置。";
        }
        res.action=best;return res;
    }
};
} // namespace night
