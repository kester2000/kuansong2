#pragma once
#include "inference.hpp"
#include <optional>

namespace kuansong_old {
struct Forecast {
    double expected_cost=0, exit_info=0, win=0, pass=0, audible=0;
    bool forced_terrain=false,possible_exit_block=false;
    int terrain_outcomes=0;
};
enum class Cue {hit,quiet,rustle,splash,escape,trap,heat,heart,box,other};
inline Cue cue(const Cell& c) {
    if(c.attach=="BOX"||c.attach=="HEATBOX"||c.attach=="JAMMERBOX")return Cue::box;
    if(c.terrain=="GRASS"||c.terrain=="BERRY")return Cue::rustle;
    if(c.terrain=="WATER"||c.terrain=="PORTAL"||c.terrain=="ONEWAYPORTAL")return Cue::splash;
    if(c.terrain=="EMPTY")return Cue::quiet;
    if(c.terrain=="EXIT")return Cue::escape;
    if(c.terrain=="TRAP")return Cue::trap;
    if(c.terrain=="HEAT")return Cue::heat;
    if(c.terrain=="HEART")return Cue::heart;
    return Cue::other;
}
inline bool birth_tile(const Cell& c) {
    return c.terrain!="EXIT"&&c.terrain!="HEAT"&&c.terrain!="HEART"&&
        c.attach!="COIN"&&c.attach!="BOX"&&c.attach!="HEATBOX"&&c.attach!="JAMMERBOX";
}

// review-forecast.visit and summarize, for the opening DM. Only slots that
// affect one of the five local cells need to be assigned without replacement.
inline std::optional<std::array<Forecast,4>> local_forecast(const Pool& pool,int exits,
                                                             const std::string& shape, const Board* board=nullptr,
        Point from={0,0}, bool birth=true,int last=-1,bool quiet=false,bool heard=false,
        const std::set<int>& repeated={},bool escape=true) {
    if((!shape.empty()&&shape.size()!=12)||exits<0||exits>=9||pool.size()>32)return {};
    std::vector<const Block*> normal,exit_blocks;
    for(const auto& b:catalog)if(pool.count(b.id))(b.id[0]=='E'?exit_blocks:normal).push_back(&b);
    if(int(normal.size())<9-exits||int(exit_blocks.size())<exits||
       normal.size()+exit_blocks.size()!=pool.size())return {};
    auto heat=[](const Block* b){return std::any_of(std::begin(b->cells),std::end(b->cells),[](const Cell& c){return c.terrain=="HEAT";});};
    auto box=[](const Block* b){return std::any_of(std::begin(b->cells),std::end(b->cells),[](const Cell& c){return c.attach=="HEATBOX";});};
    std::vector<std::vector<const Block*>> branches{normal};
    if(std::any_of(normal.begin(),normal.end(),heat)&&std::any_of(normal.begin(),normal.end(),box)){
        std::vector<const Block*> a,b;
        std::copy_if(normal.begin(),normal.end(),std::back_inserter(a),[&](auto p){return !heat(p);});
        std::copy_if(normal.begin(),normal.end(),std::back_inserter(b),[&](auto p){return !box(p);});
        if(std::min(a.size(),b.size())>=size_t(9-exits))branches={a,b};
    }
    struct Mass {double total=0, exits=0;};
    std::array<std::array<Mass,26>,4> rows{};
    double total=0;
    for(const auto& normals:branches)for(int sr=0;sr<3;++sr)for(int sc=0;sc<3;++sc){
        std::array<int,5> idx{},slot{};
        std::vector<int> keys;
        for(int i=0;i<5;++i){
            int r=sr+(i?dr[i-1]:0),c=sc+(i?dc[i-1]:0);
            idx[i]=wrap(r)%3*3+wrap(c)%3;
            int key=wrap(r)/3*3+wrap(c)/3;
            auto it=std::find(keys.begin(),keys.end(),key);
            slot[i]=int(it-keys.begin());
            if(it==keys.end())keys.push_back(key);
        }
        std::array<const Block*,3> assigned{};
        auto visit=[&](auto&& self,int depth,int used_exit,double weight)->void{
            if(depth<int(keys.size())){
                for(int e=0;e<=1;++e){
                    if(birth&&!depth&&e)continue;
                    const auto& group=e?exit_blocks:normals;
                    int used=e?used_exit:depth-used_exit,remaining=(e?exits:9-exits)-used;
                    if(remaining<=0||int(group.size())<=used)continue;
                    double mass=weight*remaining/(9-depth)/(int(group.size())-used);
                    for(const auto* b:group){
                        if(std::find(assigned.begin(),assigned.begin()+depth,b)!=assigned.begin()+depth)continue;
                        if(birth&&!depth&&!birth_tile(b->cells[idx[0]]))continue;
                        bool compatible=true;
                        if(board)for(int i=0;i<5;++i)if(slot[i]==depth){
                            auto p=i?next(from,i-1):from;
                            const auto& types=(*board)[index(p)].types;
                            if(!types.empty()&&!types.count(std::string(b->cells[idx[i]].terrain)))compatible=false;
                        }
                        if(!compatible)continue;
                        assigned[depth]=b;self(self,depth+1,used_exit+e,mass);
                    }
                }
                return;
            }
            const auto& center=assigned[0]->cells[idx[0]];
            std::array<Cue,4> cues;
            int wall_mask=0;
            for(int d=0;d<4;++d){
                const auto& cell=assigned[slot[d+1]]->cells[idx[d+1]];
                int wall=std::max(center.walls[d],cell.walls[d^1]);
                bool closed=wall==1||wall==3;
                if(!shape.empty()&&(shape.substr(3*d,3)=="墙")!=closed)return;
                if(closed)wall_mask|=1<<d;
                if(birth&&cell.attach=="COIN"&&cell.terrain!="HEAT"&&cell.terrain!="HEART"&&(wall==0||wall==4))return;
                cues[d]=(closed||(wall==2&&last!=d))?Cue::hit:cue(cell);
            }
            total+=weight;
            for(int d=0;d<4;++d){
                auto& row=rows[d][cues[d]==Cue::hit?10+wall_mask:size_t(cues[d])];row.total+=weight;
                if(assigned[slot[d+1]]->id[0]=='E')row.exits+=weight;
            }
        };
        visit(visit,0,0,1./branches.size());
    }
    if(total<=0)return {};
    std::array<Forecast,4> output{};
    for(int d=0;d<4;++d){
        double prior=0;
        for(const auto& row:rows[d])prior+=row.exits/total;
        for(int i=0;i<26;++i){
            auto& row=rows[d][i];
            if(!row.total)continue;
            double p=row.total/total,post=row.exits/row.total;
            auto k=i>=10?Cue::hit:Cue(i);
            auto& f=output[d];
            const bool hit=k==Cue::hit,win=escape&&k==Cue::escape;
            f.forced_terrain |= k==Cue::trap||k==Cue::heat||k==Cue::heart;
            f.terrain_outcomes+=!hit;
            f.possible_exit_block |= row.exits>0;
            if(!quiet&&(k==Cue::rustle||k==Cue::splash))f.audible+=p;
            bool uncertain=k==Cue::box||k==Cue::trap||k==Cue::heat||k==Cue::heart;
            f.expected_cost+=p*(-2*std::log2(p)-(win?0:(hit?2:1)+int(repeated.count(d)))-
                (!quiet&&(k==Cue::rustle||k==Cue::splash)?(heard?18:4):0)-(hit||uncertain?6:0));
            f.pass+=p*!hit;
            f.win+=p*(win?100:0);
            if(escape&&post>0&&prior>0)f.exit_info+=p*post*std::log2(post/prior);
            if(escape&&post<1&&prior<1)f.exit_info+=p*(1-post)*std::log2((1-post)/(1-prior));
        }
    }
    return output;
}
}


