#pragma once
#include "diagrams.hpp"
#include <algorithm>
#include <array>
#include <bit>
#include <bitset>
#include <cmath>
#include <numeric>
#include <random>
#include <string>
#include <vector>
using namespace std;

namespace night {
using Mask = uint32_t;
constexpr int dr[] = {-1,1,0,0}, dc[] = {0,0,-1,1};
inline int coord(int r,int c) { return (r+9)%9*9+(c+9)%9; }
inline int offset(int src,int dst) { return coord(dst/9-src/9,dst%9-src%9); }
inline int signed9(int x) {return x>4?x-9:x;}
inline int directionCode(int from,int to) {
    int v=offset(from,to), r=signed9(v/9), c=signed9(v%9);
    return ((r>0)-(r<0)+1)*3+(c>0)-(c<0)+1;
}
inline int sizeOf(Mask a) {return popcount(a);}
inline int first(Mask a) {return countr_zero(a);}
template<class F> inline void each(Mask mask,F f) {
    while(mask){int i=first(mask);mask &= mask-1;f(i);}
}
inline bool single(Mask a){return a && !(a&(a-1));}
inline int loc(int p){return p/9%3*3+p%3;}
inline int slot(int p){return p/27*3+p%9/3;}
inline int place(int s,int l){return (s/3*3+l/3)*9+s%3*3+l%3;}
inline int step(int p,int d){return coord(p/9+dr[d],p%9+dc[d]);}
enum EventKind { MOVE,WALL,ENDTURN,ROUND,BUTTON_TOTAL,CAPTURE };
enum Tone { QUIET,GRASS,WET,TRAP,BERRY,MASKED,ESCAPED };
struct Event {
    int kind, actor, arg, tone, bearing, dash, seq;
    int flags=0; // first public sound, later public sound, heartbeat
};
#include "disclosure.hpp"
struct State {
    Disclosure revealed;
    array<Mask,9> domain{};
    int pos[2]{}, startPos[2]{}, phase[2]{};
    array<int,9> parity{},seen[2]{}, roundNew[2]{};
    int doorSteps[9][9]{};
    array<int,9> scored[2]{},claimed[2]{};
    int firstBlocks[2]{};
    int firstCells[2]{};
};
struct Pool {
    vector<const Diagram*> block;
    Mask all=0,exits=0,heart=0;
    int n()const{return int(block.size());}
    const Tile& tile(int b,int p)const{return block[b]->tile[loc(p)];}
    explicit Pool(const vector<string>& ids) {
        for(auto& b:diagrams)if(find(ids.begin(),ids.end(),b.id)!=ids.end()){
            Mask bit=1u<<n();all|=bit;
            if(b.id[0]=='E')exits|=bit;
            for(auto& t:b.tile)if(t.ground==9)heart|=bit;
            block.push_back(&b);
        }
    }
    bool reduce(State& w)const {
        // Unit propagation on distinct block IDs and the single escape block.
        for(;;){
            Mask fixed=0; int exitSlot=-1,possible=0;
            for(int s=0;s<9;++s){
                Mask m=w.domain[s]; if(!m)return false;
                if(single(m)){if(fixed&m)return false;fixed|=m;}
                if(!(m&~exits)){if(exitSlot>=0)return false;exitSlot=s;}
                if(m&exits)possible++;
            }
            if(!possible)return false;
            bool changed=false;
            for(int s=0;s<9;++s){
                Mask m=w.domain[s];
                if(!single(m))m&=~fixed;
                if(exitSlot>=0 && s!=exitSlot)m&=~exits;
                if(possible==1 && (m&exits))m&=exits;
                if(!m)return false;
                if(m!=w.domain[s]){w.domain[s]=m;changed=true;}
            }
            if(!changed)return true;
        }
    }
    vector<State> init(bool start)const {
        vector<State> out;
        for(int l=0;l<9;++l)for(int j=0;j<81;++j){
            int p=place(0,l);
            if(start&&slot(j)==0)continue;
            State w;w.domain.fill(all);w.startPos[0]=w.pos[0]=p;w.startPos[1]=w.pos[1]=j;
            if(start)for(int v:{p,j}){
                Mask ok=0;
                each(w.domain[slot(v)]&~exits,[&](int b){
                    const Tile& t=tile(b,v);
                    if(t.item==1 || (t.item>=3 && t.item<=5) || t.ground==9 || t.ground==6)return;
                    // An adjacent coin inside this template is already provable before assembly.
                    int possibleExits=0;
                    for(int d=0;d<4;++d){
                        int next=step(v,d);
                        if(slot(next)==slot(v)){
                            if(!pass(t.wall[d],false))continue;
                            const Tile& neighbor=tile(b,next);
                            if(neighbor.ground==6 || neighbor.ground==9 ||
                               (neighbor.item>=3 && neighbor.item<=5))continue;
                            if(neighbor.item==1)return;
                        }
                        ++possibleExits;
                    }
                    if(possibleExits>=2)ok|=1u<<b;
                });
                w.domain[slot(v)]=ok;
            }
            if(w.domain[0] && w.domain[slot(j)])out.push_back(w);
        }
        return out;
    }
    static bool pass(int type,bool dash){return type==0 || type==4 || (type==2&&dash);}
    int rawWall(int b,int p,int d)const{return tile(b,p).wall[d];}
    bool toggled(const State& w,int b,int p,int d)const {
        return popcount(unsigned(tile(b,p).switches[d]&w.parity[slot(p)]))%2;
    }
    int wallType(const State& w,int b,int nb,int p,int d)const{
        int v=step(p,d),type=rawWall(b,p,d);
        bool toggle=toggled(w,b,p,d);
        if(slot(v)!=slot(p)){
            type=max(type,rawWall(nb,v,d^1));
            toggle^=toggled(w,nb,v,d^1);
        }
        return type>=3&&toggle ? 7-type : type;
    }
    bool constrainEdge(State& w,int p,int d,bool dash,bool open)const{
        int v=step(p,d),s=slot(p),z=slot(v);
        Mask m=w.domain[s],n=w.domain[z],allow=0,other=0;
        if(s==z){
            each(m,[&](int b){if(pass(wallType(w,b,b,p,d),dash)==open)allow|=1u<<b;});
            w.domain[s]=allow;return allow;
        }
        // Group compatible sides by raw wall type and button state.
        Mask groups[2][10]{};
        each(m,[&](int b){groups[0][2*rawWall(b,p,d)+toggled(w,b,p,d)]|=1u<<b;});
        each(n,[&](int b){groups[1][2*rawWall(b,v,d^1)+toggled(w,b,v,d^1)]|=1u<<b;});
        for(int i=0;i<10;++i)if(groups[0][i])for(int k=0;k<10;++k)if(groups[1][k]){
            int t=max(i/2,k/2);
            if(t>=3&&((i^k)&1))t=7-t;
            if(pass(t,dash)!=open)continue;
            Mask a=groups[0][i],c=groups[1][k];
            allow|=single(c)?a&~c:a;
            other|=single(a)?c&~a:c;
        }
        w.domain[s]=allow;w.domain[z]=other;
        return allow&&other;
    }
    bool groundMatches(int g,int tone,int parity)const{
        if(g==4 || tone==ESCAPED)return g==4 && tone==ESCAPED;
        if(tone==MASKED)return g!=5 || !parity;
        if(tone==BERRY)return g==8;
        if(g==5)return tone==(parity?TRAP:GRASS);
        if(g==1||g==8)return tone==GRASS;
        if(g==2||g==3||g==7)return tone==WET;
        return tone==QUIET;
    }
    void land(State w,int a,int dest,const Event& e,vector<State>& out,bool emerge)const{
        int s=slot(dest),l=loc(dest),bit=1<<l;
        if(e.bearing>=0 && directionCode(w.pos[0],dest)!=e.bearing)return;
        Mask plain=0,portals=0,possiblySealed=0;
        each(w.domain[s],[&](int b){
            const Tile& t=tile(b,dest);
            if(!groundMatches(t.ground,e.tone,(w.parity[s]&bit)!=0))return;
            if(a==0 && t.ground==8 && e.tone==GRASS)return;
            if(t.ground==3&&!emerge){
                portals|=1u<<b;
                // A sealed paired exit can convert this gate into a puddle.
                auto canSeal=[&](int p){
                    for(int d=0;d<4;++d)
                        if(slot(step(p,d))==s && (rawWall(b,p,d)==0||rawWall(b,p,d)==2))return false;
                    return true;
                };
                if(canSeal(dest)||canSeal(place(s,t.portal)))possiblySealed|=1u<<b;
            }else plain|=1u<<b;
        });
        if(!(plain|portals))return;
        w.pos[a]=dest;
        if(e.bearing!=-3)w.revealed.landmark(a,dest,e.tone);
        if(a==0 && e.bearing==-2)w.revealed.sound(dest,w.pos[1]);
        if(a==0 && (e.tone==WET||e.tone==GRASS||e.tone==BERRY))w.revealed.everSound=true;
        if(!((w.seen[0][s]|w.seen[1][s])&bit)){w.roundNew[a][s]|=bit;w.claimed[a][s]|=bit;}
        if(!emerge){
            const int explored=w.scored[0][s]|w.scored[1][s];
            if(!explored)w.firstBlocks[a]|=1<<s;
            if(!(explored&bit))++w.firstCells[a];
            w.scored[a][s]|=bit;
        }
        w.seen[a][s]|=bit;w.parity[s]^=bit;
        w.doorSteps[s][l]++;
        auto add=[&](Mask m,int phase){
            if(!m)return;
            State branch=w; branch.domain[s]=m;branch.phase[a]=phase;
            if(reduce(branch))out.push_back(branch);
        };
        add(plain,0);add(portals,2);add(possiblySealed,0);
    }
    // With repeated visits a template may contribute zero or two presses but never one.
    // Prefix and suffix sums show whether each contribution has support in the other slots.
    bool exactRoundTotal(State& w,int required,const int (&counts)[9][32])const{
        array<vector<int>,9> values;
        bool hasGap=false;
        for(int z=0;z<9;++z){
            auto& v=values[z];
            each(w.domain[z],[&](int b){v.push_back(counts[z][b]);});
            if(v.empty())return false;
            sort(v.begin(),v.end());
            v.erase(unique(v.begin(),v.end()),v.end());
            hasGap|=int(v.size())!=v.back()-v.front()+1;
        }
        if(!hasGap){
            int low=0,high=0;
            for(const auto& v:values){low+=v.front();high+=v.back();}
            if(required<low || required>high)return false;
            for(int z=0;z<9;++z)each(w.domain[z],[&](int b){
                int rest=required-counts[z][b];
                if(rest<low-values[z].front() || rest>high-values[z].back())w.domain[z]&=~(1u<<b);
            });
            return true;
        }
        array<vector<unsigned char>,10> prefix,suffix;
        for(int i=0;i<=9;++i){prefix[i].resize(required+1);suffix[i].resize(required+1);}
        prefix[0][0]=suffix[9][0]=1;
        auto extend=[&](const auto& from,const auto& parts,auto& to){
            for(int value:parts)for(int n=0;n<=required-value;++n)if(from[n])to[n+value]=1;
        };
        for(int z=0;z<9;++z)extend(prefix[z],values[z],prefix[z+1]);
        if(!prefix[9][required])return false;
        for(int z=8;z>=0;--z)extend(suffix[z+1],values[z],suffix[z]);
        for(int z=0;z<9;++z){
            for(int value:values[z]){
                int remaining=required-value;
                bool fits=false;
                for(int n=0;n<=remaining && !fits;++n)fits=prefix[z][n] && suffix[z+1][remaining-n];
                if(!fits)each(w.domain[z],[&](int b){if(counts[z][b]==value)w.domain[z]&=~(1u<<b);});
            }
        }
        return true;
    }
    void advance(const State& before,const Event& e,vector<State>& out)const{
        State w=before;int a=e.actor,p=w.pos[a],s=slot(p);
        if(e.kind==CAPTURE){if(w.pos[0]==w.pos[1])out.push_back(w);return;}
        if(e.kind==ENDTURN){
            if(e.arg==2)out.push_back(w);
            else if(w.pos[0]!=w.pos[1]){w.revealed.possible.reset(offset(w.pos[0],w.pos[1]));out.push_back(w);}
            return;
        }
        if(e.kind==ROUND || e.kind==BUTTON_TOTAL){
            // Per-block minima/maxima constrain a public sum without guessing its allocation.
            for(int metric=0;metric<3;++metric){
                int required=metric==0?e.arg:metric==1?e.tone:e.bearing;
                if(required<0)continue;
                int lo[9],hi[9],totalLo=0,totalHi=0,counts[9][32]{};
                for(int k=0;k<9;++k){
                    lo[k]=999;hi[k]=0;
                    each(w.domain[k],[&](int b){
                        int n=0;
                        for(int l=0;l<9;++l){
                            int item=block[b]->tile[l].item;
                            if(metric==0 && item==2)n+=w.doorSteps[k][l];
                            if(metric>0 && item==1 && (w.roundNew[metric-1][k]&(1<<l)))++n;
                        }
                        counts[k][b]=n;lo[k]=min(lo[k],n);hi[k]=max(hi[k],n);
                    });
                    totalLo+=lo[k];totalHi+=hi[k];
                }
                if(totalLo>required||totalHi<required)return;
                if(metric==0 && required>0){
                    if(!exactRoundTotal(w,required,counts))return;
                }else for(int k=0;k<9;++k)each(w.domain[k],[&](int b){
                    int n=counts[k][b];
                    if(totalLo-lo[k]+n>required||totalHi-hi[k]+n<required)w.domain[k]&=~(1u<<b);
                });
                if(!reduce(w))return;
            }
            if(e.kind==BUTTON_TOTAL){out.push_back(w);return;}
            for(auto& row:w.doorSteps)fill(begin(row),end(row),0);
            w.roundNew[0].fill(0);w.roundNew[1].fill(0);out.push_back(w);return;
        }
        if(e.kind==WALL){
            if(w.phase[a]){if(e.arg==15)out.push_back(w);return;}
            for(int d=0;d<4;++d)if(!constrainEdge(w,p,d,true,(e.arg>>d)&1))return;
            if(reduce(w))out.push_back(w);
            return;
        }
        bool blocked=e.tone<0;
        if(w.phase[a]){
            if(blocked)return;
            if(w.phase[a]==2){if(e.tone==QUIET||e.tone==MASKED){w.phase[a]=1;out.push_back(w);}return;}
            Mask targets[9]{};
            each(w.domain[s],[&](int b){targets[tile(b,p).portal]|=1u<<b;});
            for(int l=0;l<9;++l)if(targets[l]){w.domain[s]=targets[l];land(w,a,place(s,l),e,out,true);}
            return;
        }
        if(!constrainEdge(w,p,e.arg,e.dash==e.arg,!blocked))return;
        if(blocked){if(reduce(w))out.push_back(w);return;}
        land(w,a,step(p,e.arg),e,out,false);
    }
    double mass(const State& w)const{
        // Count compatible assignments approximately with one exit and distinct singleton blocks.
        double total=0,unit=1;int n=0;
        for(int s=0;s<9;++s){int k=sizeOf(w.domain[s]&~exits);if(!k)++n;else unit*=k;}
        for(int s=0;s<9;++s){
            int k=sizeOf(w.domain[s]&~exits),e=sizeOf(w.domain[s]&exits);
            if(e && (n==0||!k))total+=unit/max(1,k)*e;
        }
        return total;
    }
};
} // namespace night
