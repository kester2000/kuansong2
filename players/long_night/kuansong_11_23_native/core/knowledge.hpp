#pragma once
#include "narration.hpp"

namespace night {
inline const array<string,10> terrainNames={"EMPTY","GRASS","WATER","PORTAL","EXIT","TRAP","HEAT","ONEWAYPORTAL","BERRY","HEART"};
inline json blankMap(){
    return json::array_t(9,json::array_t(9,json::object()));
}

// Opening-only marginal over the birth template and its seam neighbours.
// Untouched slots integrate out; there are eight regular blocks and one exit.
inline json openingPrior(const Pool& pool,int walls){
    Mask normals=pool.all&~pool.exits,heat=0,boxes=0;
    each(normals,[&](int b){for(const auto& tile:pool.block[b]->tile){
        if(tile.ground==6)heat|=1u<<b;
        if(tile.item==4)boxes|=1u<<b;
    }});
    vector<Mask> branches=heat && boxes?vector<Mask>{normals&~heat,normals&~boxes}:vector<Mask>{normals};
    vector<array<double,9>> mass(pool.n());
    double sum=0;
    for(Mask normal:branches){
        if(sizeOf(normal)<8 || !pool.exits)continue;
        each(normal,[&](int b){for(int l=0;l<9;++l){
            int p=place(4,l);
            const auto& tile=pool.tile(b,p);
            if(tile.item==1 || (tile.item>=3 && tile.item<=5) || tile.ground==9 || tile.ground==6 || tile.ground==4)continue;
            auto visit=[&](auto&& self,int d,Mask used,double weight)->void{
                if(d==4){mass[b][l]+=weight;sum+=weight;return;}
                const int next=step(p,d);
                auto allowed=[&](int neighbour){
                    const auto& adj=pool.tile(neighbour,next);
                    int edge=max(tile.wall[d],adj.wall[d^1]);
                    return Pool::pass(edge,true)==bool(walls&(1<<d)) &&
                        !(adj.item==1 && adj.ground!=6 && adj.ground!=9 && Pool::pass(edge,false));
                };
                if(slot(next)==slot(p)){
                    if(allowed(b))self(self,d+1,used,weight);
                    return;
                }
                for(Mask group:{normal,pool.exits}){
                    Mask available=group&~used;
                    int remaining=(group==normal?8:1)-sizeOf(used&group);
                    if(!available || remaining<=0)continue;
                    double share=double(remaining)/(9-sizeOf(used))/sizeOf(available);
                    each(available,[&](int other){if(allowed(other))self(self,d+1,used|(1u<<other),weight*share);});
                }
            };
            visit(visit,0,1u<<b,1./sizeOf(normal));
        }});
    }
    json candidates=json::array();
    for(int b=0;b<pool.n();++b)for(int l=0;l<9;++l)if(mass[b][l]>0)
        candidates.push_back({{"block",pool.block[b]->id},{"row",l/3+1},{"col",l%3+1},{"share",mass[b][l]/sum}});
    return candidates;
}

// Align at the origin of the actor's starting block in every compatible state.
// Only label a template terrain when every compatible domain gives the same answer.
inline json knowledgeMap(const Pool& pool,const Record& rec,const Ensemble& ensemble,int actor=0){
    json cells=blankMap();
    vector<int> refs;
    for(const auto& e:rec.events)addRef(refs,e.seq);
    const bool complete=rec.fromStart && !rec.recovery && !ensemble.pruned && ensemble.valid>0;
    const bool podUsed=any_of(rec.events.begin(),rec.events.end(),[](const Event& e){return e.kind==MOVE && e.tone==ESCAPED;});
    int determined=0,knownEdges=0;
    bitset<81> positions,births;
    if(complete){
        array<array<Mask,9>,81> possible{};
        array<bool,9> visitedBlock;visitedBlock.fill(true);
        array<bool,81> visited;
        visited.fill(true);
        for(const auto& state:ensemble.states){
            const int origin=place(slot(state.startPos[actor]),0);
            positions.set(offset(origin,state.pos[actor]));
            births.set(offset(origin,state.startPos[actor]));
            for(int i=0;i<81;++i){
                int p=coord(origin/9+i/9,origin%9+i%9);
                if(loc(i)==0)visitedBlock[slot(i)]&=bool(state.seen[actor][slot(p)]) || slot(p)==slot(state.startPos[actor]);
                possible[i][loc(p)]|=state.domain[slot(p)];
                visited[i]=visited[i] && (state.seen[actor][slot(p)]&(1<<loc(p)));
            }
        }
        for(int i=0;i<81;++i){
            if(visited[i])cells[i/9][i%9]["visited"]=true;
            if(loc(i)==0 && visitedBlock[slot(i)] && single(possible[i][0]))
                cells[i/9][i%9]["blockId"]=pool.block[first(possible[i][0])]->id;
            Mask grounds=0;
            array<Mask,4> edges{};
            for(int l=0;l<9;++l)each(possible[i][l],[&](int b){
                int g=pool.block[b]->tile[l].ground;
                grounds|=1u<<g;
                for(int d=0;d<4;++d){
                    const int center=place(4,l);
                    const int wall=pool.rawWall(b,center,d);
                    // Seams combine two templates. Doors can change after a button.
                    if(slot(step(center,d))!=4 || wall>=3)edges[d]|=1u<<5;
                    else edges[d]|=1u<<wall;
                }
                if(g==3)grounds|=1u<<7; // sealed portals can become water
            });
            for(int d=0;d<4;++d)if(single(edges[d]) && first(edges[d])<=2){
                const int kind=first(edges[d]);
                const string side(1,"udlr"[d]);
                cells[i/9][i%9]["wallKinds"][side]=kind;
                ++knownEdges;
            }
            // The single pod becomes empty ground as soon as its occupant escapes.
            // Both views can use the public receipt, even when only one seat is located.
            if(podUsed && (grounds&(1u<<4))){
                if(grounds==(1u<<4))cells[i/9][i%9]["spentExit"]=true;
                grounds=(grounds&~(1u<<4))|1u;
            }
            if(single(grounds)){
                cells[i/9][i%9]["terrain"]={terrainNames[first(grounds)]};
                ++determined;
            }
        }
    }
    if(!complete)positions.set(40);
    // The opening DM survives every later turn. Project it onto this view only
    // when the birth cell is located and the edge's present state is certain.
    if(actor==0 && complete && rec.openingWall>=0 && births.count()==1){
        int cell=0;while(!births[cell])++cell;
        for(int d=0;d<4;++d){
            unsigned possibilities=0;
            const unsigned observed=1u<<((rec.openingWall>>d)&1);
            for(const auto& w:ensemble.states){
                const int p=w.startPos[0],q=step(p,d);
                bool changed=false;
                each(w.domain[slot(p)],[&](int b){changed|=pool.toggled(w,b,p,d);});
                if(slot(p)!=slot(q))
                    each(w.domain[slot(q)],[&](int b){changed|=pool.toggled(w,b,q,d^1);});
                if(!changed)possibilities|=observed;
                else for(int open=0;open<=1;++open){
                    State candidate=w;
                    if(pool.constrainEdge(candidate,p,d,true,open))possibilities|=1u<<open;
                }
                if(possibilities==3)break;
            }
            if(possibilities==1 || possibilities==2)
                cells[cell/9][cell%9][string(1,"udlr"[d])]=possibilities==2?"空":"墙";
        }
    }
    const auto latestMove=find_if(rec.events.rbegin(),rec.events.rend(),[&](const Event& e){return e.kind==MOVE && e.actor==actor;});
    if(positions.count()==1 && latestMove!=rec.events.rend() && latestMove->tone==ESCAPED)
        for(int p=0;p<81;++p)if(positions[p]){
            cells[p/9][p%9]["terrain"]={"EMPTY"};
            cells[p/9][p%9]["spentExit"]=true;
        }
    json markers=json::array();
    for(int p=0;p<81;++p)if(positions[p])
        markers.push_back({{"r",p/9},{"c",p%9},{"id",rec.pid^actor},{"tentative",positions.count()>1}});
    // A wall clue describes that instant only. A later move can change location
    // or toggle a door, even if it came from the other player.
    if(actor==0 && positions.count()==1 && !rec.events.empty() && rec.events.back().kind==WALL){
        for(int p=0;p<81;++p)if(positions[p])for(int d=0;d<4;++d)
            cells[p/9][p%9][string(1,"udlr"[d])]=(rec.events.back().arg&(1<<d))?"空":"墙";
    }
    return {{"n",9},{"cells",cells},{"markers",move(markers)},{"blockAligned",complete},
        {"title",actor==0?"本人视角 · 已知地图":"对手视角 · 本席推断"},
        {"basis",(determined || knownEdges)?("常规出生模型中，逐一对齐相容位置和区块后，"+to_string(determined)+" 格的地形一致，"+to_string(knownEdges)+" 条有向区块内边的类型一致。"):
            complete?"问号表示地形待定，图中按出生区块对齐。":"区块边界待定，中心只表示该席的相对原点。"},
        {"evidence_seq",refs}};
}

inline json explain(const Record& rec,const Pool& pool,const Ensemble& ensemble,json knowledge){
    knowledge["version"]=1;
    knowledge["map"]=knowledgeMap(pool,rec,ensemble);
    if(rec.openingWall>=0){
        auto cells=blankMap();
        for(int d=0;d<4;++d)
            cells[4][4][string(1,"udlr"[d])]=(rec.openingWall&(1<<d))?"空":"墙";
        knowledge["openingMap"]={{"n",9},{"cells",move(cells)},
            {"markers",json::array({{{"r",4},{"c",4},{"id",rec.pid}}})},
            {"blockAligned",false},{"candidates",openingPrior(pool,rec.openingWall)},{"title","出生点 · 开局墙信"},{"basis",wallString(rec.openingWall)},
            {"evidence_seq",{rec.openingWallSeq}}};
    }
    knowledge["otherMaps"]=json::array({knowledgeMap(pool,rec,ensemble,1)});
    knowledge["validSamples"]=ensemble.valid;
    knowledge["states"]=ensemble.states.size();
    for(const auto& e:rec.events)if(e.kind==BUTTON_TOTAL){
        string text="裁判公布该回合踩按钮 "+to_string(e.arg)+" 次。C++ 按双方整回合落点核对，各区块能贡献的次数相加必须恰好等于公告。";
        const auto audit=find_if(ensemble.buttonAudits.begin(),ensemble.buttonAudits.end(),[&](const auto& row){return row.seq==e.seq;});
        if(audit!=ensemble.buttonAudits.end()){
            text+="公告前后保留的位置状态数为 "+to_string(audit->before)+" 和 "+to_string(audit->after)+"。";
            auto names=[&](Mask mask){
                string result;each(mask,[&](int b){if(!result.empty())result+="、";result+=pool.block[b]->id;});return result;
            };
            if(audit->fromOpening && ensemble.valid){
                if(audit->excluded)text+="可从本人经过的区块候选中排除 "+names(audit->excluded)+"。";
                if(audit->newlyCertain)text+="这条公告使本人经过 "+names(audit->newlyCertain)+" 区块得到确认。";
            }
        }
        knowledge["facts"].push_back({{"kind","buttons"},{"text",text},{"evidence_seq",{e.seq}}});
    }else if(e.kind==MOVE && e.tone==ESCAPED){
        knowledge["facts"].push_back({{"text",string("裁判确认")+(e.actor?"对手":"本人")+"该步抵达逃生舱。舱已用尽，该格现为空地。"},{"evidence_seq",{e.seq}}});
    }else if(e.kind==CAPTURE){
        knowledge["facts"].push_back({{"kind","capture"},{"text","裁判确认发生捕捉，双方在捕捉时同格。"},{"evidence_seq",{e.seq}}});
    }
    if(rec.fromStart)knowledge["spawnBasis"]="按常规出生方案核对：两人分居不同的非舱区块，在最大连通区域内至少有两条通路。本格及一步可达格有金币时排除；先检验到舱和另一出生点的五步距离，再按规则放宽距离。";
    if(!ensemble.valid || rec.recovery || !rec.fromStart)
        knowledge["limitation"]="当前线索需要放宽模型或重新定位，位置推测仅供参考。";
    if(rec.randomResetSeq>=0){
        knowledge["facts"].push_back({{"kind","teleport"},{"text","裁判已随机传送。常规落点避开剩余金币及一步可达金币的格子，也避开逃生舱、热源和其他在场玩家周围九格。若没有合格落点，裁判退回最大连通区域抽取。"},{"evidence_seq",{rec.randomResetSeq}}});
        knowledge["limitation"]="传送后的图使用新的相对原点。开局墙信描述原出生格，传送时的剩余金币和门状态仍待定位。";
    }
    if(ensemble.valid && rec.fromStart){
        map<pair<int,int>,double> weight;
        vector<double> visited(pool.n());
        Mask proved=pool.all;
        if(ensemble.pruned || rec.recovery)proved=0;
        for(const auto& w:ensemble.states){
            Mask fixed=0;
            for(int z=0;z<9;++z)if((w.seen[0][z] || z==slot(w.startPos[0])) && single(w.domain[z]))fixed|=w.domain[z];
            proved&=fixed;
        }
        double sum=0;
        for(const auto& sample:ensemble.samples){
            const auto& w=ensemble.states[sample.state];
            const auto p=w.startPos[0];
            for(int z=0;z<9;++z)if(w.seen[0][z] || z==slot(p))visited[sample.layout.id[z]]+=sample.weight;
            weight[{sample.layout.id[slot(p)],loc(p)}]+=sample.weight;
            sum+=sample.weight;
        }
        json blocks=json::array();
        for(int b=0;b<pool.n();++b)if(visited[b]>0)
            blocks.push_back({{"id",pool.block[b]->id},{"share",min(1.,visited[b]/sum)},{"confirmed",bool(proved&(1u<<b))}});
        stable_sort(blocks.begin(),blocks.end(),[](const json& a,const json& b){return a.at("share")>b.at("share");});
        knowledge["visitedBlocks"]=move(blocks);
        json origins=json::array();
        for(const auto& [key,value]:weight)
            origins.push_back({{"block",pool.block[key.first]->id},{"row",key.second/3+1},
                {"col",key.second%3+1},{"share",value/sum}});
        sort(origins.begin(),origins.end(),[](const json& a,const json& b){return a.at("share")>b.at("share");});
        knowledge["birthCandidates"]=move(origins);
    }
    return knowledge;
}
}
