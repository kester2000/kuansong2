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
        if(!eligible[a]||!eligible[b]||component[a]!=component[b])return 0;
        auto exitDist=distances(exitCell),fromA=distances(a);
        // The common branch is distance >=5 from the exit and the other spawn.
        // On cramped maps determine which fallback actually has a feasible pair.
        for(int level=0;level<3;++level){
            auto allowed=[&](int p){return eligible[p]&&(level!=0||exitDist[p]>=5);};
            int nA=0,nB=0;
            for(int p=0;p<81;++p)if(allowed(p)){
                ++nA;
                if(slot(a)!=slot(p)&&(level==2||fromA[p]>=5))++nB;
            }
            if(allowed(a)&&allowed(b)&&nB && (level==2||fromA[b]>=5))return 1./(nA*nB);
            if(nB&&allowed(a))return 0;
            if(nA<2)continue;
            for(int p=0;p<81;++p)if(allowed(p)){
                auto dist=distances(p);
                for(int q=p+1;q<81;++q)if(allowed(q)&&slot(p)!=slot(q)&&(level==2||dist[q]>=5))return 0;
            }
        }
        return 0;
    }
};
