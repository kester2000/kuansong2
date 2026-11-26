#pragma once
#include "observations.hpp"
#include <map>
namespace night {
struct Arrangement {
    array<int,9> id{};
};
using Engine=mt19937;
inline double draw(Engine& rng){return generate_canonical<double,32>(rng);}
struct Matching {
    // Prefix DP over subsets of the nine slots. The last assigned block must be the sole exit.
    vector<int> order;
    vector<array<double,512>> ways;
    array<Mask,32> slots{};
    double total=0;
    Matching(const Pool& pool,const State& w,int heart){
        each(pool.all&~pool.exits,[&](int b){order.push_back(b);});
        ways.resize(order.size()+1);ways[0].fill(0);ways[0][0]=1;
        for(int b=0;b<pool.n();++b)for(int s=0;s<9;++s)if(w.domain[s]&(1u<<b))slots[b]|=1u<<s;
        if(heart==0)each(pool.heart,[&](int b){slots[b]=0;});
        for(size_t i=0;i<order.size();++i){
            int b=order[i];bool required=heart==1&&(pool.heart&(1u<<b));
            auto& prev=ways[i];auto& next=ways[i+1];
            if(required)next.fill(0);else next=prev;
            for(Mask m=0;m<511;++m)if(prev[m]){
                each(slots[b]&~m,[&](int s){next[m|(1<<s)]+=prev[m];});
            }
        }
        for(int s=0;s<9;++s)total+=ways.back()[511^(1<<s)]*sizeOf(w.domain[s]&pool.exits);
    }
    static int pick(Mask mask,Engine& rng){int k=rng()%sizeOf(mask);while(k--)mask&=mask-1;return first(mask);}
    Arrangement sample(const Pool& pool,const State& w,int heart,Engine& rng)const{
        Arrangement board;double u=draw(rng)*total;Mask mask=511;
        for(int s=0;s<9;++s){
            double wt=ways.back()[511^(1<<s)]*sizeOf(w.domain[s]&pool.exits);
            if(u<wt){mask^=1<<s;board.id[s]=pick(w.domain[s]&pool.exits,rng);break;}u-=wt;
        }
        for(int i=int(order.size())-1;i>=0&&mask;--i){
            int b=order[i];double t=draw(rng)*ways[i+1][mask];
            if(!(heart==1 && (pool.heart&(1u<<b)))){
                if(t<ways[i][mask])continue;
                t-=ways[i][mask];
            }
            for(Mask rem=slots[b]&mask;rem;rem&=rem-1){
                int s=first(rem);double k=ways[i][mask^(1<<s)];
                if(t<k){board.id[s]=b;mask^=1<<s;break;}t-=k;
            }
        }
        return board;
    }
};
struct Board {
    array<int,81> ground{},item{},exitTo{};
    array<array<int,4>,81> edge{},switches{};
    Board(const Pool& pool,const Arrangement& layout,const State& w){
        for(int p=0;p<81;++p){
            int b=layout.id[slot(p)];const auto& t=pool.tile(b,p);
            ground[p]=t.ground;item[p]=t.item;
            exitTo[p]=place(slot(p),t.portal);
            for(int d=0;d<4;++d){
                int v=step(p,d),n=layout.id[slot(v)];
                edge[p][d]=pool.wallType(w,b,n,p,d);
                switches[p][d]=t.switches[d];
            }
        }
        for(int p=0;p<81;++p)if(ground[p]==3){
            bool sealed=true;for(int t:edge[p])if(t==0||t==2)sealed=false;
            if(sealed)ground[p]=ground[exitTo[p]]=7;
        }
    }
};
#include "spawn.hpp"
struct Sample {
    int state;
    Arrangement layout;
    double weight;
};
struct ButtonAudit {
    int seq,before,after;
    Mask excluded,newlyCertain;
    bool fromOpening;
};
struct Ensemble {
    const Pool& pool;
    Record& rec;
    vector<State> states;
    vector<Sample> samples;
    vector<ButtonAudit> buttonAudits;
    int valid=0,attempts=0;
    bool pruned=false;
    Engine rng;
    Ensemble(const Pool& pool,Record& rec):pool(pool),rec(rec),rng(1936853u+rec.pid*91u+rec.events.size()*1031u){
        infer();
        generate();
    }
    pair<Mask,Mask> visitedTemplates(const vector<State>& alternatives)const{
        Mask possible=0,certain=pool.all;
        for(const auto& w:alternatives){
            Mask fixed=0;
            for(int z=0;z<9;++z)if(w.seen[0][z] || z==slot(w.startPos[0])){
                possible|=w.domain[z];
                if(single(w.domain[z]))fixed|=w.domain[z];
            }
            certain&=fixed;
        }
        return {possible,certain};
    }
    void infer(){
        for(int k=0;k<4;++k){
            buttonAudits.clear();
            states=pool.init(rec.fromStart);
            vector<State> next;
            bool failed=false;
            for(size_t i=0;i<rec.events.size();++i){
                next.clear();for(auto& w:states)pool.advance(w,rec.events[i],next);
                if(next.empty()){
                    // No model fits: re-anchor both players after the last inconsistent event.
                    rec.events.erase(rec.events.begin(),rec.events.begin()+i+(rec.events[i].kind!=WALL));
                    rec.fromStart=false;rec.proposals.clear();rec.recovery++;failed=true;break;
                }
                if(rec.events[i].kind==BUTTON_TOTAL){
                    auto before=visitedTemplates(states),after=visitedTemplates(next);
                    buttonAudits.push_back({rec.events[i].seq,int(states.size()),int(next.size()),
                        before.first&~after.first,after.second&~before.second,rec.fromStart && !rec.recovery && !pruned});
                }
                states.swap(next);
                if(states.size()>1600){
                    shuffle(states.begin(),states.end(),rng);
                    stable_sort(states.begin(),states.end(),[&](const State& a,const State& b){return pool.mass(a)>pool.mass(b);});
                    pruned=true;
                    states.resize(1600);
                }
            }
            if(!failed)return;
        }
        buttonAudits.clear();rec.events.clear();rec.fromStart=false;states=pool.init(false);
    }
    bool verify(const State& w,const Arrangement& layout,double& spawnWeight)const{
        State s;
        for(int z=0;z<9;++z)s.domain[z]=1u<<layout.id[z];
        s.pos[0]=w.startPos[0];s.pos[1]=w.startPos[1];
        Board board(pool,layout,s);
        int doors=0,coins[2]{};bool madeSound[2]{};
#ifdef KUANSONG_RIVAL_INTENT
        bool firstRivalStep=true,knowsWalls=rec.fromStart;
        double logLikelihood=0.;
#ifdef KUANSONG_RIVAL_BEARING
        int projectedSound=-1;
#endif
#endif
        for(auto& e:rec.events){
            int a=e.actor,p=s.pos[a],d=e.arg;
            if(e.kind==CAPTURE){if(p!=s.pos[a^1])return false;continue;}
            if(e.kind==ENDTURN){
                if(e.arg!=2 && p==s.pos[a^1])return false;
#ifdef KUANSONG_RIVAL_INTENT
                if(a==1){
                    firstRivalStep=true;
                    knowsWalls=e.arg==0;
#ifdef KUANSONG_RIVAL_BEARING
                    projectedSound=-1;
#endif
                }
#endif
                continue;
            }
            if(e.kind==BUTTON_TOTAL){if(doors!=e.arg)return false;continue;}
            if(e.kind==ROUND){
                if((e.arg>=0&&doors!=e.arg)||(e.tone>=0&&coins[0]!=e.tone)||(e.bearing>=0&&coins[1]!=e.bearing))return false;
                doors=coins[0]=coins[1]=0;continue;
            }
            if(e.kind==WALL){
                int seen=0;
                for(int j=0;j<4;++j)if(s.phase[a]||pool.pass(board.edge[p][j],true))seen|=1<<j;
                if(seen!=e.arg)return false;
                continue;
            }
            bool emerge=s.phase[a]==1;
#ifdef KUANSONG_RIVAL_INTENT
            if(a==1 && firstRivalStep && !s.phase[a]){
                array<double,4> preference{1.,1.,1.,1.};
                for(int j=0;j<4;++j){
                    // Private wall reports describe the edge, including hedges,
                    // whereas actually traversing it also depends on momentum.
                    if(knowsWalls && !pool.pass(board.edge[p][j],true))preference[j]=.12;
#ifdef KUANSONG_RIVAL_BEARING
                    if(projectedSound>=0){
                        const int code=directionCode(p,projectedSound);
                        const int toward=dr[j]*(code/3-1)+dc[j]*(code%3-1);
                        preference[j]*=toward>0?1.9:toward<0?.72:1.;
                    }
#endif
                }
                // A mixture leaves room for exploration, bluffs and mistakes.
                const double probability=.45+.55*4*preference[d]/accumulate(preference.begin(),preference.end(),0.);
                logLikelihood+=log(probability);
            }
            if(a==1)firstRivalStep=false;
#endif
            if(s.phase[a]){
                if(e.tone<0)return false;
                if(--s.phase[a]){if(e.tone!=QUIET&&e.tone!=MASKED)return false;continue;}
                p=board.exitTo[p];
            }else{
                bool pass=pool.pass(board.edge[p][d],d==e.dash);
                if(pass!=(e.tone>=0))return false;
                if(!pass)continue;
                p=step(p,d);
            }
            int g=board.ground[p],l=loc(p),z=slot(p),bit=1<<l;
            if(!pool.groundMatches(g,e.tone,s.parity[z]&bit))return false;
            if(a==0&&g==8&&e.tone==GRASS)return false;
            bool emitted=g==1||g==2||g==3||g==7||g==8||(g==5&&!(s.parity[z]&bit));
            if(rec.fromStart && ((e.flags&1)&&madeSound[a]))return false;
            if(rec.fromStart && ((e.flags&2)&&!madeSound[a]))return false;
            madeSound[a]|=emitted;
            s.pos[a]=p;
#ifdef KUANSONG_RIVAL_BEARING
            if(a==0){
                if(emerge)projectedSound=-1;
                else if(projectedSound>=0)projectedSound=step(projectedSound,d);
                if(e.flags&2){
                    const int listener=s.pos[1],code=directionCode(listener,p);
                    projectedSound=coord(listener/9+2*(code/3-1),listener%9+2*(code%3-1));
                }
            }
#endif
            if(e.bearing>=0 && directionCode(s.pos[0],p)!=e.bearing)return false;
            if(g==3&&!emerge)s.phase[a]=2;
            s.parity[z]^=bit;
            if(board.item[p]==1){++coins[a];board.item[p]=0;}
            if(board.item[p]==2){
                ++doors;
                for(int j=0;j<9;++j)for(int side=0;side<4;++side){
                    int at=place(z,j),v=step(at,side);
                    if(!(board.switches[at][side]&bit)||board.edge[at][side]<3)continue;
                    board.edge[at][side]=7-board.edge[at][side];
                    if(slot(v)!=z)board.edge[v][side^1]=board.edge[at][side];
                }
            }
        }
        if(s.pos[0]!=w.pos[0]||s.pos[1]!=w.pos[1]||s.phase[0]!=w.phase[0]||s.phase[1]!=w.phase[1])return false;
        if(rec.fromStart){State empty;Board initial(pool,layout,empty);SpawnGraph graph(initial);spawnWeight=graph.likelihood(w.startPos[rec.pid],w.startPos[rec.pid^1]);}
#ifdef KUANSONG_RIVAL_INTENT
        if(rec.fromStart)spawnWeight*=exp(clamp(logLikelihood,-1.5,1.5));
#endif
        return true;
    }
    void generate(){
        if(states.empty()){rec.proposals.clear();return;}
        // Equal domain vectors share a matching table; build them lazily for selected worlds.
        map<array<Mask,9>,double> counts;
        vector<double> mass(states.size());
        for(size_t i=0;i<states.size();++i){
            auto& w=states[i];auto [it,fresh]=counts.try_emplace(w.domain,0);
            if(fresh)it->second=Matching(pool,w,rec.heart).total;
            mass[i]=it->second;
        }
        if(accumulate(mass.begin(),mass.end(),0.)==0){
            rec.recovery++;rec.heart=-1;
            for(size_t i=0;i<states.size();++i)mass[i]=Matching(pool,states[i],-1).total;
        }
        discrete_distribution<int> choose(mass.begin(),mass.end());
        map<array<Mask,9>,Matching> cache;
        constexpr int target=160;
        vector<Sample> spawnFallback,domainFallback;
        // Retain a limited number of old proposals, replay them against the new
        // evidence, then draw fresh layouts so a previously rare offset can return.
        map<pair<int,int>,vector<int>> origins;
        for(int i=0;i<int(states.size());++i)
            origins[{states[i].startPos[0],states[i].startPos[1]}].push_back(i);
        vector<size_t> offsets;
        for(size_t p=0;p+12<=rec.proposals.size();p+=12)offsets.push_back(p);
        shuffle(offsets.begin(),offsets.end(),rng);
        for(size_t p:offsets){
            if(valid>=target/3)break;
            Arrangement layout;bool ok=true,hasHeart=false;
            for(int s=0;s<9;++s){
                int b=rec.proposals[p+s]-'A';if(b<0||b>=pool.n()){ok=false;break;}
                layout.id[s]=b;hasHeart|=bool(pool.heart&(1u<<b));
            }
            if(!ok||(rec.heart>=0 && bool(rec.heart)!=hasHeart))continue;
            int l=rec.proposals[p+9]-'A';
            int j=(rec.proposals[p+10]-'A')*16+rec.proposals[p+11]-'A';
            if(l<0||l>=9||j<0||j>=81)continue;
            auto found=origins.find({place(0,l),j});if(found==origins.end())continue;
            for(int idx:found->second){
                auto& w=states[idx];bool fits=true;
                for(int z=0;z<9;++z)if(!(w.domain[z]&(1u<<layout.id[z])))fits=false;
                if(!fits)continue;
                double wt=1;
                if(verify(w,layout,wt)&&wt>0){samples.push_back({idx,layout,wt});++valid;break;}
            }
        }
        int reused=valid;
        for(int i=0;i<2500 && valid<target;++i){
            int idx=choose(rng);auto& w=states[idx];
            if(!mass[idx])continue;
            if(cache.size()>100)cache.clear();
            auto [it,fresh]=cache.try_emplace(w.domain,pool,w,rec.heart);
            Arrangement layout=it->second.sample(pool,w,rec.heart,rng);
            ++attempts;double wt=1;
            if(verify(w,layout,wt)){
                if(wt>0){samples.push_back({idx,layout,wt});++valid;}
                else if(spawnFallback.size()<target)spawnFallback.push_back({idx,layout,1});
            }else if(domainFallback.size()<target)domainFallback.push_back({idx,layout,1});
        }
        rec.proposals.clear();
        if(!valid){samples=spawnFallback.empty()?move(domainFallback):move(spawnFallback);}
        else{
            // Fresh samples first in memory for diagnostics; the next call shuffles the pool.
            if(reused)rotate(samples.begin(),samples.begin()+reused,samples.end());
            for(auto& x:samples){
                auto& w=states[x.state];
                for(int b:x.layout.id)rec.proposals+=char('A'+b);
                rec.proposals+=char('A'+loc(w.startPos[0]));
                rec.proposals+=char('A'+w.startPos[1]/16);
                rec.proposals+=char('A'+w.startPos[1]%16);
            }
        }
    }
};
} // namespace night
