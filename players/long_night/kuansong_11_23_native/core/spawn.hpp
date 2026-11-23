#pragma once
// Included after Board. All coordinates here belong to a sampled candidate assembly.
struct SpawnGraph {
    std::array<std::array<int,4>,81> to{};
    int deg[81]{}, component[81]{},areaSize[82]{},largest=0,exitCell=0;
    bool eligible[81]{};
    explicit SpawnGraph(const Board& board){
        for(int p=0;p<81;++p){
            if(board.ground[p]==4)exitCell=p;
            for(int d=0;d<4;++d){
                int v=step(p,d);
                if(!Pool::pass(board.edge[p][d],false))continue;
                auto solid=[&](int x){int item=board.item[x];return board.ground[x]==6||board.ground[x]==9||(item>=3&&item<=5);};
                if(solid(p)||solid(v))continue;
                to[p][deg[p]++]=v;
            }
        }
        int nextComponent=0;
        for(int p=0;p<81;++p)if(!component[p]){
            int group=++nextComponent,q[81]={p},tail=1;component[p]=group;
            for(int h=0;h<tail;++h)for(int j=0;j<deg[q[h]];++j){
                int v=to[q[h]][j];if(component[v])continue;
                component[v]=group;q[tail++]=v;
            }
            areaSize[group]=tail;largest=std::max(largest,tail);
        }
        for(int p=0;p<81;++p){
            eligible[p]=areaSize[component[p]]==largest && deg[p]>=2 && slot(p)!=slot(exitCell) && board.item[p]!=1;
            for(int j=0;j<deg[p];++j)if(board.item[to[p][j]]==1)eligible[p]=false;
        }
    }
    std::array<int,81> distances(int src)const{
        std::array<int,81> dist;dist.fill(99);int q[81]={src},tail=1;dist[src]=0;
        for(int h=0;h<tail;++h){
            int p=q[h];for(int k=0;k<deg[p];++k){int v=to[p][k];if(dist[v]!=99)continue;dist[v]=dist[p]+1;q[tail++]=v;}
        }
        return dist;
    }
    double likelihood(int a,int b)const{
        if(!eligible[a] || !eligible[b] || slot(a)==slot(b) || component[a]!=component[b])return 0;
        const auto exitDist=distances(exitCell);
        // The referee shuffles the first seat, backtracks when no partner works,
        // then shuffles the eligible second seats. Count only viable first seats.
        for(int level=0;level<3;++level){
            vector<int> cells;
            for(int p=0;p<81;++p)if(eligible[p] && (level!=0 || exitDist[p]>=5))cells.push_back(p);
            int viableFirst=0,partnersForA=0;
            bool fits=false;
            for(int p:cells){
                const auto dist=distances(p);
                int partners=0;
                for(int q:cells){
                    if(component[p]!=component[q] || slot(p)==slot(q) || (level!=2 && dist[q]<5))continue;
                    ++partners;
                    if(p==a && q==b)fits=true;
                }
                viableFirst+=partners>0;
                if(p==a)partnersForA=partners;
            }
            if(viableFirst)return fits?1./(viableFirst*partnersForA):0;
        }
        return 0;
    }
};
