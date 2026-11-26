#pragma once
#include "plan.hpp"
#include <memory>
#ifdef KUANSONG_FIELD_HUNTER
#include "../../field-turn-prior.hpp"
#endif
namespace night {
// A reachable state records momentum only where a hedge can use it. Buttons with the
// same set of controlled edges share a switch bit. Portal phases need no momentum.
struct Scenario {
    struct Node {int p,phase,h;};
    const State& w;
    Board board;
    int enemyPos,origin,baseCount=0,groups=0,start=0;
    vector<Node> nodes;
    int ids[81][5]{},gates[81][3]{},doorMask[81][4]{},button[81]{};
    vector<array<int,4>> go;
    vector<int> enemyDistance;
#ifdef KUANSONG_FIELD_HUNTER
    array<float,81> rivalVisits{},rivalEnds{};
    int rivalRange=11;
#endif
    vector<array<float,12>> value;
    array<float,81> endValue{},novelty{},leak{};
    vector<unsigned char> trap;
    double weight;
    Scenario(const Planner& pl,const Sample& sample):
        w(pl.worlds.states[sample.state]),board(pl.pool,sample.layout,w),
        enemyPos(w.pos[1]),origin(w.pos[0]),weight(sample.weight*pl.scale){
        setupSwitches();setupGraph();
        start=node(origin,w.phase[0],pl.rec.dash);
#ifdef KUANSONG_FIELD_HUNTER
#ifdef KUANSONG_RIVAL_LONG_PATH
        int steps=0;
        for(const auto& e:pl.rec.events)if(e.actor==1){
            if(e.kind==MOVE && e.tone>=0)++steps;
            if(e.kind==ENDTURN){if(steps>=4)rivalRange=16;steps=0;}
        }
#endif
        simulateRival();
#endif
        calcDanger();
        utilities(pl);
    }
    void setupSwitches(){
        vector<vector<pair<int,int>>> groupsOfEdges;
        for(int p=0;p<81;++p)if(board.item[p]==2){
            vector<pair<int,int>> toggles;
            for(int l=0;l<9;++l)for(int d=0;d<4;++d){
                int u=place(slot(p),l),v=step(u,d);
                if(!(board.switches[u][d]&(1<<loc(p))))continue;
                int low=min(u,v),from=(u==low?d:d^1);
                pair<int,int> e={low,from};
                if(find(toggles.begin(),toggles.end(),e)==toggles.end())toggles.push_back(e);
            }
            sort(toggles.begin(),toggles.end());
            if(toggles.empty())continue;
            auto it=find(groupsOfEdges.begin(),groupsOfEdges.end(),toggles);
            int k=it-groupsOfEdges.begin();
            if(k>=3)continue;
            if(it==groupsOfEdges.end()){
                groupsOfEdges.push_back(toggles);
                for(auto [u,d]:toggles){
                    doorMask[u][d]|=1<<k;doorMask[step(u,d)][d^1]|=1<<k;
                }
            }
            button[p]=1<<k;
        }
        groups=groupsOfEdges.size();
    }
    int node(int p,int phase,int h)const{return phase?gates[p][phase]:ids[p][h<0?4:h];}
    void setupGraph(){
        auto add=[&](int p,int phase,int h){int n=nodes.size();nodes.push_back({p,phase,h});return n;};
        for(int p=0;p<81;++p){
            int normal=add(p,0,-1);fill(begin(ids[p]),end(ids[p]),normal);
            for(int d=0;d<4;++d)if(board.edge[p][d]==2)ids[p][d]=add(p,0,d);
            if(board.ground[p]==3||(w.phase[0]&&p==origin)||(w.phase[1]&&p==enemyPos)){
                gates[p][1]=add(p,1,-1);gates[p][2]=add(p,2,-1);
            }
        }
        baseCount=nodes.size();int total=baseCount*(1<<groups);
        go.resize(total);trap.resize(total);
        for(int i=0;i<total;++i){
            int mask=i/baseCount;
            auto [p,phase,h]=nodes[i%baseCount];
            trap[i]=board.ground[p]==5 && (w.parity[slot(p)]&(1<<loc(p)));
            for(int d=0;d<4;++d){
                int q=p,ph=phase;
                if(ph){if(--ph==0)q=board.exitTo[p];}
                else{
                    int wall=board.edge[p][d];
                    if(wall>=3 && (popcount(unsigned(mask&doorMask[p][d]))&1))wall=7-wall;
                    if(!Pool::pass(wall,d==h)){go[i][d]=-1;continue;}
                    q=step(p,d);if(board.ground[q]==3)ph=2;
                }
                int nextMask=(phase==2)?mask:(mask^button[q]);
                go[i][d]=nextMask*baseCount+node(q,ph,d);
            }
        }
    }
    int position(int n)const{return nodes[n%baseCount].p;}
#ifdef KUANSONG_FIELD_HUNTER
    void simulateRival(){
        // The five columns remember the last direction, including a fresh
        // turn. A portal, a wall or an active trap changes the next state.
        vector<array<float,5>> mass(go.size()),next(go.size());
        mass[node(enemyPos,w.phase[1],-1)][4]=1.;
        rivalVisits[enemyPos]=1.;
        const int horizon=rivalRange==16?12:8;
        for(int stepNo=0;stepNo<horizon;++stepNo){
            fill(next.begin(),next.end(),array<float,5>{});
            for(int i=0;i<int(go.size());++i)for(int last=0;last<5;++last){
                const double current=mass[i][last];
                if(current<.00001)continue;
                auto odds=field_turns::direction_weights(last,stepNo);
                // A new wall report may make a blind opening collision less
                // likely. Later steps retain the chance of an unknown wall.
                if(!stepNo)for(int d=0;d<4;++d)if(go[i][d]<0)odds[d]*=.15;
#ifdef KUANSONG_RIVAL_NEW_CELLS
                // Field junctions compare successful directions only. Keep the
                // original probability of hitting a wall or ending this turn.
                double openWeight=0,adjustedWeight=0;
                auto adjusted=odds;
                for(int d=0;d<4;++d)if(go[i][d]>=0){
                    int q=position(go[i][d]);
                    bool seenBefore=w.seen[1][slot(q)]&(1<<loc(q));
                    bool backtracks=last<4 && d==(last^1);
                    if(!seenBefore && !backtracks && q!=position(i))adjusted[d]*=2.;
                    openWeight+=odds[d];
                    adjustedWeight+=adjusted[d];
                }
                if(adjustedWeight>0)for(int d=0;d<4;++d)if(go[i][d]>=0)
                    odds[d]=adjusted[d]*openWeight/adjustedWeight;
#endif
                const double unit=current/accumulate(odds.begin(),odds.end(),0.);
                const int from=position(i);
                rivalEnds[from]+=unit*odds[4];
                for(int d=0;d<4;++d){
                    const double part=unit*odds[d];
                    const int to=go[i][d];
                    if(to<0){rivalEnds[from]+=part;continue;}
                    int p=position(to);
                    rivalVisits[p]+=part;
                    if(board.ground[p]==4)continue;
                    if(trap[to] || stepNo+1==horizon)rivalEnds[p]+=part;
                    else next[to][d]+=part;
                }
            }
            mass.swap(next);
        }
    }
    double rivalRisk(int p,double pin)const{
        const double passed=clamp(double(rivalVisits[p]),0.,1.);
        const double blind=.15*passed+.85*min(1.,double(rivalEnds[p]));
        const double guided=enemyDistance[p]>rivalRange?0.:exp(-.10*enemyDistance[p]);
        return (1.-pin)*blind+pin*(.18*passed+.82*guided);
    }
#endif
    void calcDanger(){
        vector<int> dist(go.size(),99),queue;
        int source=node(enemyPos,w.phase[1],-1);dist[source]=0;queue.push_back(source);
        enemyDistance.assign(81,99);enemyDistance[enemyPos]=0;
        for(size_t i=0;i<queue.size();++i){
            int u=queue[i];
#ifdef KUANSONG_FIELD_HUNTER
            if(dist[u]>=rivalRange)continue;
#else
            if(dist[u]>=11)continue;
#endif
            for(int v:go[u])if(v>=0&&dist[v]==99){
                dist[v]=dist[u]+1;int p=position(v);enemyDistance[p]=min(enemyDistance[p],dist[v]);
                if(board.ground[p]!=4&&!trap[v])queue.push_back(v);
            }
        }
    }
    void utilities(const Planner& pl){
        int ours=0,theirs=0;
        for(int s=0;s<9;++s){
            ours+=sizeOf(w.seen[0][s]);theirs+=sizeOf(w.seen[1][s]);
        }
        double lead=clamp((ours-theirs)*.45,-8.,8.);
        bool protectedNext=pl.rec.round==1&&pl.rec.pid==0;
        for(int p=0;p<81;++p){
            int r=enemyDistance[p];
            double pin=w.revealed.riskEstimate(p,enemyPos);
            double danger=r>11?.04:exp(-.080*r);
            double risk=danger*(.13+.87*pin);
#ifdef KUANSONG_FIELD_HUNTER
            risk=rivalRisk(p,pin);
#endif
            double newPin=w.revealed.everSound?w.revealed.riskEstimate(p,enemyPos,true):pin;
            leak[p]=float((23+34*danger)*(newPin-pin)+2*(1-pin));
            if(protectedNext)risk*=.28;
            endValue[p]=float(lead-96*risk);
            int s=slot(p),bit=1<<loc(p);
            if(!(w.seen[0][s]&bit) && p!=origin){
                novelty[p]=float((ours<10?6:ours<20?4:2)+4*(w.seen[0][s]==0));
            }
        }
        value.resize(go.size());
        for(int depth=0;depth<12;++depth)for(int i=0;i<int(go.size());++i){
            int p=position(i),rel=offset(origin,p);
            float base=endValue[p];
            if(p==enemyPos&&pl.rec.round>1)base=max(base,float(10+89*sqrt(pl.enemy[rel])));
            if(board.ground[p]==4)base=float(50+49*sqrt(pl.exit[rel]));
            float best=base;
            if(depth && board.ground[p]!=4){
                for(int to:go[i])if(to>=0){
                    int q=position(to),delta=offset(origin,q);
                    float bonus=0;
                    if(board.item[q]==1&& !((w.seen[0][slot(q)]|w.seen[1][slot(q)])&(1<<loc(q))))
                        bonus=float(14+28*sqrt(pl.coin[delta]));
                    float cont=trap[to]?endValue[q]:value[to][depth-1];
                    if(q==enemyPos&&pl.rec.round>1)cont=max(cont,float(10+89*sqrt(pl.enemy[delta])));
                    best=max(best,float(.91*cont-1));
                    best=max(best,endValue[q]+novelty[q]+bonus);
                }
            }
            value[i][depth]=best;
        }
    }
    int observed(int dest,int from,int extraParity=0)const{
        auto [p,phase,h]=nodes[dest%baseCount];(void)h;
        if(nodes[from%baseCount].phase==2)return QUIET;
        int g=board.ground[p];
        if(g==5){bool active=(w.parity[slot(p)]&(1<<loc(p)))!=0;if(active!=bool(extraParity))return TRAP;}
        if(g==8)return BERRY;
        if(g==1||g==5)return GRASS;
        if(g==2||g==3||g==7)return WET;
        return QUIET;
    }
};
struct Particle {
    int sample,node;
    int trail[4]={-1,-1,-1,-1};
};
struct BeliefSearch{
    const Planner& pl;
    vector<Scenario> boards;
    int depthLimit=3;
    bool enemyStayed=false;
    BeliefSearch(const Planner& p):pl(p){
        int lastOpMoves=0;
        for(auto& e:p.rec.events){
            if(e.kind==MOVE && e.actor && e.tone>=0)++lastOpMoves;
            if(e.kind==ENDTURN && e.actor){
                enemyStayed=lastOpMoves==0 && e.arg==1;
                lastOpMoves=0;
            }
        }
        boards.reserve(pl.worlds.samples.size());
        for(auto& sample:pl.worlds.samples)boards.emplace_back(pl,sample);
    }
    double stop(const Scenario& s,int p)const{
        if(p==s.enemyPos && pl.rec.round>1)return 100;
        return s.endValue[p];
    }
    double branch(const vector<Particle>& particles,int depth,int left,Decision* root=nullptr)const{
        double stopVal=0,mass=0;
        for(auto& x:particles){auto& s=boards[x.sample];stopVal+=s.weight*stop(s,s.position(x.node));mass+=s.weight;}
        if(!left)return stopVal;
        double best=stopVal;
        int choice=4;
        if(!depth && enemyStayed && !pl.rec.requests && pl.rec.round>1){
            // Consecutive stationary turns can end the match; value falls when exploration trails.
            double stall=0;for(auto& x:particles){auto& s=boards[x.sample];int diff=0;
                for(int k=0;k<9;++k)diff+=sizeOf(s.w.seen[0][k])-sizeOf(s.w.seen[1][k]);
                stall+=s.weight*(diff>0?37:diff<0?-65:0);
            }
            if(pl.enemy[0]<.5)best+=stall;
        }
        for(int d=0;d<4;++d){
            array<vector<Particle>,6> groups;double total=0;
            for(auto x:particles){
                auto& s=boards[x.sample];int to=s.go[x.node][d],old=s.position(x.node);
                if(to<0){total+=s.weight*(stop(s,old)+2.5);continue;}
                int q=s.position(to);
                if(s.board.ground[q]==4){total+=s.weight*100;continue;}
                bool revisited=false;int parity=0;
                for(int i=0;i<depth;++i)if(x.trail[i]==q){revisited=true;parity^=1;}
                int tone=s.observed(to,x.node,parity);
                bool already=(s.w.seen[0][slot(q)]|s.w.seen[1][slot(q)])&(1<<loc(q));
                double gain=revisited?-.6:s.novelty[q]*.65;
                if(s.board.item[q]==1&&!already&&!revisited)gain+=18;
                bool vulnerable=!(pl.rec.round==1&&pl.rec.pid==0);
                if(vulnerable && (tone==WET||tone==GRASS||tone==BERRY))gain-=s.leak[q];
                if(tone==TRAP)total+=s.weight*(stop(s,q)+gain);
                else if(left==1)total+=s.weight*(stop(s,q)+gain);
                else if(depth+1>=depthLimit){
                    total+=s.weight*(gain+.95*s.value[to][min(11,left-1)]);
                }else{
                    total+=s.weight*gain;
                    x.trail[depth]=q;x.node=to;groups[tone].push_back(x);
                }
            }
            for(auto& sub:groups)if(!sub.empty())total+=.975*branch(sub,depth+1,left-1);
            if(root)root->value[d]=total;
            if(total>best+.02*mass){best=total;choice=d;}
        }
        if(root)root->action=choice;
        return best;
    }
    Decision choose()const{
        Decision res;res.bestRel=max_element(pl.enemy.begin(),pl.enemy.end())-pl.enemy.begin();res.chance=pl.enemy[res.bestRel];
        res.topBlock=max_element(pl.blockProb.begin(),pl.blockProb.end())-pl.blockProb.begin();res.blockChance=pl.blockProb[res.topBlock];
        if(boards.empty())return pl.fallback();
        vector<Particle> all;for(size_t i=0;i<boards.size();++i)all.push_back({int(i),boards[i].start});
        if(pl.rec.requests<11)branch(all,0,11-pl.rec.requests,&res);
        if(pl.rec.round==1 && pl.rec.pid==1 && !enemyStayed && pl.rec.requests==0){
            if(*max_element(res.value.begin(),res.value.end())<45)res.action=4;
        }
        if(res.action==4){
            if(pl.rec.requests>=11)res.reason="本次已移动十一回，停在当前格结束行动。";
            else if(pl.rec.round>1&&pl.enemy[0]>.12)res.reason="位置候选重合，当前停止有机会立即捕捉对手。";
            else if(pl.rec.round==1&&pl.rec.pid==1)res.reason="后手首轮收步，减少下轮先手可利用的轨迹线索。";
            else res.reason="继续走动有暴露位置或撞墙的风险，停在当前格等对手留下新线索。";
        }else if(pl.rec.round>1&&res.chance>.42)res.reason="按对手公开轨迹推算终点，比较途中撞墙风险后向可尝试点杀的路线移动。";
        else res.reason="比较候选地图中前几步的声响、墙形和收益，沿较有机会探索或逃生的方向前进。";
        return res;
    }
};
} // namespace night
