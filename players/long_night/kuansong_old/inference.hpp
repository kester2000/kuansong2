#pragma once
#include "catalog.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <queue>
#include <set>
#include <string>
#include <vector>

namespace kuansong_old {
using Point=std::pair<int,int>;
inline constexpr int dr[]{-1,1,0,0}, dc[]{0,0,-1,1};
inline int wrap(int v) {return (v%9+9)%9;}
inline Point next(Point p,int d) {return {wrap(p.first+dr[d]),wrap(p.second+dc[d])};}
using WallMap=std::map<Point,std::string>;
using Pool=std::set<std::string>;

struct Tile {
    std::set<std::string> types;
    bool plain=true;
    std::array<std::set<int>,4> kinds;
    bool known() const {return types.size()==1;}
};
using Board=std::array<Tile,81>;
inline int index(Point p) {return p.first*9+p.second;}
inline Board infer(const Pool& pool,const WallMap& reports) {
    Board board;
    std::vector<const Block*> candidates;
    for (const auto& b:catalog) if(pool.empty()||pool.count(b.id)) candidates.push_back(&b);
    for(int pr=0;pr<3;++pr) for(int pc=0;pc<3;++pc) {
        auto address=[&](Point p) {
            int r=wrap(p.first-pr),c=wrap(p.second-pc);
            return std::pair<int,int>{r/3*3+c/3,r%3*3+c%3};
        };
        std::array<std::vector<const Block*>,9> domains;
        domains.fill(candidates);
        bool possible=true;
        for(const auto& [p,walls]:reports) {
            auto [slot,i]=address(p);
            auto& bs=domains[slot];
            bs.erase(std::remove_if(bs.begin(),bs.end(),[&](const Block* b){
                for(int d=0;d<4;++d) {
                    bool closed=walls.substr(d*3,3)=="墙";
                    auto k=b->cells[i].walls[d];
                    if(k==1&&!closed) return true;
                    int r=i/3+dr[d],c=i%3+dc[d];
                    if(k==0&&closed&&r>=0&&r<3&&c>=0&&c<3) return true;
                }
                return false;
            }),bs.end());
            if(bs.empty()){possible=false;break;}
        }
        if(!possible) continue;
        for(int r=0;r<9;++r) for(int c=0;c<9;++c) {
            auto [slot,i]=address({r,c});
            auto& tile=board[r*9+c];
            for(auto* b:domains[slot]) {
                tile.types.emplace(b->cells[i].terrain);
                tile.plain &= b->cells[i].terrain=="EMPTY"&&b->cells[i].attach=="EMPTY";
                for(int d=0;d<4;++d)tile.kinds[d].insert(b->cells[i].walls[d]);
            }
        }
    }
    return board;
}

inline int edge(const Board& board,const WallMap& walls,Point from,int d) {
    for(int side=0;side<2;++side) {
        auto p=side?next(from,d):from;
        int dir=side?(d^1):d;
        auto report=walls.find(p);
        if(report!=walls.end())return report->second.substr(dir*3,3)=="墙"?1:0;
    }
    const auto& a=board[index(from)].kinds[d];
    const auto& b=board[index(next(from,d))].kinds[d^1];
    if(a==std::set<int>{1}||b==std::set<int>{1})return 1;
    return a==std::set<int>{0}&&b==std::set<int>{0}?0:-1;
}

inline std::array<int,81> frontiers(const Board& board,const WallMap& walls,const std::set<Point>& visited) {
    std::array<int,81> distance;
    distance.fill(100);
    std::queue<Point> queue;
    for(int r=0;r<9;++r)for(int c=0;c<9;++c)if(!visited.count({r,c})){
        distance[r*9+c]=0;queue.push({r,c});
    }
    while(!queue.empty()) {
        auto p=queue.front();queue.pop();
        for(int d=0;d<4;++d){
            auto q=next(p,d);int v=distance[index(p)],e=edge(board,walls,q,d^1);
            if(distance[index(q)]!=100||e==1||(v>0&&e!=0))continue;
            distance[index(q)]=v+1;queue.push(q);
        }
    }
    return distance;
}

// passive-play.assess searches a two- or three-command retreat to fresh ground.
inline int passive_penalty(const Board& board,const WallMap& walls,Point from,
                          const std::set<Point>& visited,const std::vector<int>& moves,int d){
    std::vector<int> path=moves;path.push_back(d);
    for(int size=2;size<=8&&2*size<=int(path.size());++size){
        auto begin=path.end()-size;
        if(!std::equal(begin,path.end(),begin-size))continue;
        int r=0,c=0;
        for(auto it=begin;it!=path.end();++it){r+=dr[*it];c+=dc[*it];}
        if(!r&&!c)return -48;
    }
    if(moves.empty()||(moves.back()^1)!=d)return 0;
    std::queue<std::pair<Point,int>> queue;
    queue.push({from,0});std::set<Point> seen{from};
    while(!queue.empty()){
        auto [p,depth]=queue.front();queue.pop();
        for(int i=0;i<4;++i){
            if(!depth&&i!=d)continue;
            auto q=next(p,i);
            if(edge(board,walls,p,i)!=0||seen.count(q))continue;
            if(!visited.count(q)&&depth)return -2;
            const auto& tile=board[index(q)];
            if(!visited.count(q)||depth>=2||tile.types.empty()||!tile.plain)continue;
            seen.insert(q);queue.push({q,depth+1});
        }
    }
    return -28;
}

// action-table.routeValues discounts command count, uncertain edges and terrain.
inline double route_value(const Board& board,const WallMap& walls,Point from,int first,
                          const std::set<Point>& goals) {
    if(goals.empty())return 0;
    using Entry=std::pair<double,Point>;
    std::priority_queue<Entry> queue;
    std::array<double,81> best{};
    auto extend=[&](Point p,int d,double value) {
        auto q=next(p,d);int e=edge(board,walls,p,d);
        if(e==1||q==from)return;
        double score=value*(e==0?1:.65)*(board[index(q)].known()?1:.8);
        if(score>best[index(q)]){best[index(q)]=score;queue.push({score,q});}
    };
    extend(from,first,100);
    while(!queue.empty()){
        auto [value,p]=queue.top();queue.pop();
        if(value<best[index(p)])continue;
        if(goals.count(p))return value;
        for(int d=0;d<4;++d)extend(p,d,value*.88);
    }
    return 0;
}
}


