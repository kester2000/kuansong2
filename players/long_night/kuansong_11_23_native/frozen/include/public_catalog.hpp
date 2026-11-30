#pragma once

namespace night {
// Check which shifts let the two public trails fit the printed catalogue.
// The listener's block-grid alignment is unknown. A shift is ruled out only
// if all nine alignments fail, allowing any printed tile in each block.
struct PublicCatalog {
    const Pool& pool;
    Mask tone[9][3]{}, edge[9][4][2][2]{};

    explicit PublicCatalog(const Pool& pool):pool(pool){
        for(int b=0;b<pool.n();++b)for(int cell=0;cell<9;++cell){
            const Tile& t=pool.block[b]->tile[cell];
            const int g=t.ground;
            int observed=(g==1||g==5||g==8)?GRASS:(g==2||g==3||g==7)?WET:QUIET;
            if(g!=4)tone[cell][observed]|=Mask(1)<<b;
            for(int d=0;d<4;++d){
                int row=cell/3+dr[d],col=cell%3+dc[d];
                bool boundary=row<0||row>=3||col<0||col>=3;
                for(int sprint=0;sprint<2;++sprint)for(int blocked=0;blocked<2;++blocked){
                    if(boundary||t.wall[d]>=3||Pool::pass(t.wall[d],sprint)!=bool(blocked))
                        edge[cell][d][sprint][blocked]|=Mask(1)<<b;
                }
            }
        }
    }

    struct Landmark {int pos;array<Mask,9> allowed;};
    vector<Landmark> landmarks(const Disclosure& history,int actor)const{
        vector<Landmark> notes;
        for(int p=0;p<81;++p){
            int signal=history.tones[actor][p];
            bool hasEdge=false;
            for(int d=0;d<4;++d)hasEdge|=history.publicEdges[actor][p][d]!=0;
            if(!signal&&!hasEdge)continue;
            Landmark note{p,{}};
            for(int cell=0;cell<9;++cell){
                Mask allowed=signal?tone[cell][signal-1]:pool.all;
                for(int d=0;d<4;++d){
                    unsigned seen=history.publicEdges[actor][p][d];
                    for(int bit=0;seen;++bit,seen>>=1)if(seen&1)
                        allowed&=edge[cell][d][bit/2][bit%2];
                }
                note.allowed[cell]=allowed;
            }
            notes.push_back(note);
        }
        return notes;
    }

    static bool fit(array<Mask,9>& slots,const vector<Landmark>& notes,int shift){
        for(const Landmark& note:notes){
            int p=Disclosure::shifted(note.pos,shift);
            if(!(slots[slot(p)]&=note.allowed[loc(p)]))return false;
        }
        return true;
    }

    bitset<81> offsets(const Disclosure& history)const{
        if(history.possible.count()<2)return history.possible;
        auto ours=landmarks(history,0),theirs=landmarks(history,1);
        if(ours.size()<2||theirs.size()<2)return history.possible;
        array<array<Mask,9>,9> fixed{};
        array<bool,9> viable{};
        for(int grid=0;grid<9;++grid){
            fixed[grid].fill(pool.all);
            viable[grid]=fit(fixed[grid],theirs,coord(grid/3,grid%3));
        }
        bitset<81> result=history.possible;
        for(int err=0;err<81;++err)if(result[err]){
            bool compatible=false;
            for(int grid=0;grid<9&&!compatible;++grid)if(viable[grid]){
                auto slots=fixed[grid];
                compatible=fit(slots,ours,coord(grid/3+err/9,grid%3+err%9));
            }
            if(!compatible){
                // An inconsistent public receipt can occur during recovery.
                // In that case the catalogue cannot support narrowing this world.
                if(!err)return history.possible;
                result.reset(err);
            }
        }
        return result;
    }
};
}
