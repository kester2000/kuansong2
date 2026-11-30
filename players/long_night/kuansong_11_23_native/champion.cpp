#include "knowledge.hpp"
#include "numbered-sounds.hpp"
#ifdef KUANSONG_TRAIL_FINISH_207
#include "trail_finish.hpp"
#endif
#if defined(KUANSONG_OUTCOME_FINISH) || defined(KUANSONG_OUTCOME_CONSENSUS)
#include "outcome_finish.hpp"
#endif
#ifdef KUANSONG_GATE_RETURN
#include "gate_return.hpp"
#endif
#ifdef KUANSONG_QUIET_CONTINUATION
#include "quiet_continuation.hpp"
#endif
#include <iostream>

using namespace night;
#ifdef KUANSONG_ARCHIPELAGO
#include "../archipelago.hpp"
#endif
#ifdef KUANSONG_ISLAND
#include "island.hpp"
#endif
json frozenDecision(const json& input);

// The referee awards one point for a new square and another for its first
// visitor. Portal transit can pick up a coin without earning exploration.
static double stopEquity(int gap,bool capture,int round) {
    if(capture)return round==1?.5:1.;
    return gap>0?1.:gap<0?0.:.5;
}

static double nextSettlement(const Ensemble& ensemble,const Sample& sample,int gap,int direction) {
    const auto& record=ensemble.rec;
    const auto& world=ensemble.states[sample.state];
    const auto& pool=ensemble.pool;
    int p=world.pos[0],q=step(p,direction);
    if(world.phase[0]) {
        if(world.phase[0]==2)return stopEquity(gap,p==world.pos[1],record.round);
        q=place(slot(p),pool.tile(sample.layout.id[slot(p)],p).portal);
    }else {
        int wall=pool.wallType(world,sample.layout.id[slot(p)],sample.layout.id[slot(q)],p,direction);
        if(!Pool::pass(wall,record.dash==direction)) {
            // A collision hands over without settling, but still checks capture.
            return p==world.pos[1]?stopEquity(gap,true,record.round):.35;
        }
    }
    const auto& tile=pool.tile(sample.layout.id[slot(q)],q);
    if(tile.ground==4)return 1.;
    if(tile.item>=3 && tile.item<=5)return .35; // Moving a box can fail.
    const int z=slot(q),bit=1<<loc(q);
    if(!world.phase[0] && !(world.scored[0][z]&bit))gap+=1+!(world.scored[1][z]&bit);
    if(tile.item==1 && !((world.seen[0][z]|world.seen[1][z])&bit))gap+=30;
    if(q!=world.pos[1] && tile.ground==5 && (world.parity[z]&bit))return .35;
    return stopEquity(gap,q==world.pos[1],record.round);
}

static double sampledSettlement(const Ensemble& ensemble,int* next=nullptr) {
    const auto& record=ensemble.rec;
    if(record.pid!=1 || !record.fromStart || record.recovery || ensemble.valid<12)return -1.;
    auto end=find_if(record.events.rbegin(),record.events.rend(),[](const Event& e){
        return e.kind==ROUND || e.kind==ENDTURN;
    });
    if(end==record.events.rend() || end->kind!=ENDTURN || end->actor!=1 || end->arg!=1)return -1.;
    double wins=0.,weight=0.,squared=0.;
    array<double,4> nextWins{};
    for(const auto& sample:ensemble.samples) {
        const auto& world=ensemble.states[sample.state];
#ifdef KUANSONG_RULE_207
        int tiles[2]{};
        int gap=3*(sizeOf(world.firstBlocks[0])-sizeOf(world.firstBlocks[1]));
#else
        int gap=world.firstCells[0]-world.firstCells[1];
#endif
        for(int z=0;z<9;++z) {
#ifdef KUANSONG_RULE_207
            for(int a=0;a<2;++a)tiles[a]+=sizeOf(world.scored[a][z]);
            gap+=2*(int(world.scored[0][z]!=0)-int(world.scored[1][z]!=0));
#else
            gap+=sizeOf(world.scored[0][z])-sizeOf(world.scored[1][z]);
#endif
            each(world.claimed[0][z]|world.claimed[1][z],[&](int cell){
                if(ensemble.pool.tile(sample.layout.id[z],place(z,cell)).item==1)
                    gap+=(world.claimed[0][z]&(1<<cell))?30:-30;
            });
        }
#ifdef KUANSONG_RULE_207
        gap+=int(explorationScore(tiles[0])-explorationScore(tiles[1]));
#endif
        const bool capture=world.pos[0]==world.pos[1];
        // First-round capture relocates both players and cancels all-stop.
        const double equity=stopEquity(gap,capture,record.round);
        wins+=sample.weight*equity;
        if(next)for(int d=0;d<4;++d)nextWins[d]+=sample.weight*nextSettlement(ensemble,sample,gap,d);
        weight+=sample.weight;
        squared+=sample.weight*sample.weight;
    }
    if(weight<=0. || weight*weight<8.*squared)return -1.;
    if(next && wins/weight<.82) {
        const int best=int(max_element(nextWins.begin(),nextWins.end())-nextWins.begin());
        if(nextWins[best]>.59*weight && nextWins[best]>wins+.12*weight)*next=best;
    }
    return wins/weight;
}

#ifdef KUANSONG_CONTACT_207
// A player can walk straight through the target in the default end-of-turn
// capture mode. Compare stopping here to the first destination of the old move.
static bool holdLikelyContact(const Ensemble& ensemble, const string& action) {
    const auto& rec = ensemble.rec;
    if(rec.round < 2 || rec.requests == 0 || !rec.fromStart || rec.recovery || ensemble.valid < 24)
        return false;
    auto direction = find(labels.begin(), labels.begin()+4, action);
    if(direction == labels.begin()+4) return false;
    const int d = direction-labels.begin();
    double total = 0., squared = 0., here = 0., after = 0.;
    for(const auto& sample : ensemble.samples) {
        const auto& world = ensemble.states[sample.state];
        const double weight = sample.weight;
        total += weight;
        squared += weight*weight;
        if(world.phase[0] || world.phase[1]) continue;
        int p = world.pos[0], q = step(p,d);
        if(p == world.pos[1]) here += weight;
        const auto& ids = sample.layout.id;
        int wall = ensemble.pool.wallType(world,ids[slot(p)],ids[slot(q)],p,d);
        if(!Pool::pass(wall,rec.dash == d)) q = p;
        const auto& tile = ensemble.pool.tile(ids[slot(q)],q);
        // Credit a step onto a possible target even when another command would
        // be needed to finish, and credit every route into an escape pod.
        if(q == world.pos[1] || tile.ground == 4) after += weight;
    }
    return total > 0. && total*total >= 16.*squared
        && 100.*here >= archipelago::contact_percent*total && here-after >= .20*total;
}
#endif

json interval(const json& input,int begin,int end,const json& memory,int round,int turn){
    json ob={{"player_id",input.at("player_id")},{"round",round},{"turn_id",turn},
        {"legal_actions",input.at("legal_actions")},{"memory",memory}};
    for(auto key:{"public_messages","private_messages"}){
        json part=json::array();
        for(const auto& m:input.at(key)){
            int seq=m.at("seq");
            if(begin<=seq && seq<end)part.push_back(m);
        }
        ob[key]=move(part);
    }
    for(auto key:{"numbered_sounds","numbered_terrain"}){
        ob[key]=json::array();
        for(const auto& cue:input.at(key))
            if(cue.at("source")<end && cue.at("move")<end)ob[key].push_back(cue);
    }
    return ob;
}

json originalInput(const json& input){
    if(!input.contains("previous_memory"))return input;
    const auto& batch=input.at("previous_batch");
    int cursor=input.at("previous_cursor"),round=batch.at("round"),seat=input.at("player_id");
    for(auto key:{"numbered_sounds","numbered_terrain"})
        for(const auto& cue:input.at(key))if(cue.at("move")<cursor && cue.at("source")>=cursor)return input;
    int step=batch.at("step");
    const string command=batch.at("command");
    auto memory=input.at("previous_memory");
    // Rebuild the original entry's proposal memory for skipped dispatches.
    // Use only the actual receipts already visible at this decision.
    if(command!="停止" && command.size()>3){
        int remaining=int(command.size()/3)-1;
        for(const auto& msg:input.at("public_messages")){
            const int seq=msg.at("seq");
            if(seq<cursor)continue;
            const auto text=textOf(msg);
            if(has(text,"在公屏选择方向") || has(text,"本回合的完整行动轨迹"))break;
            if(!has(text,"[第 ") || numberAfter(text,"[第 ")!=step)continue;
            if(!has(text,"向 "+command.substr((step-int(batch.at("step")))*3,3)+" 移动") || has(text,"碰撞【墙壁】"))break;
            const int turn=(round-1)*2+seat+1;
            auto next=interval(input,cursor,seq+1,memory,round,turn);
            memory=frozenDecision(next).at("memory");
            cursor=seq+1;
            ++step;
            if(--remaining==0)break;
        }
    }
    return interval(input,cursor,input.at("cursor"),memory,input.at("round"),input.at("turn_id"));
}

json respond(json input) {
    sound_receipts::index(input,textOf,numberAfter);
    Record record(input);
    sound_receipts::apply(record,input,MOVE,GRASS,WET,BERRY,MASKED);
    Pool pool(record.ids);
    Ensemble ensemble(pool,record);
    json empty={{"facts",json::array()},{"hypotheses",json::array()}};
    const auto addSounds=[&](json& analysis){
        sound_receipts::grouped(input,"numbered_sounds","bearing",[&](const json& cue){
            const int dir=cue.at("bearing");
            analysis["facts"].push_back({{"text","第 "+to_string(int(cue.at("round")))+" 回合对手第 "+
                to_string(int(cue.at("step")))+(dir>=0?" 步的声响私信指向"+bearings[dir]+"。":" 步收到了方向冲突的声响私信，该步方位待定。")},
                {"evidence_seq",cue.at("evidence_seq")}});
            const int last=input.value("cursor",0)-1;
            if(last>cue.at("move") && std::find(cue.at("evidence_seq").begin(),cue.at("evidence_seq").end(),last)!=cue.at("evidence_seq").end())
                analysis["soundReceipt"]={{"source",last},{"move",cue.at("move")},{"actor",record.pid^1},{"round",cue.at("round")},{"step",cue.at("step")}};
        });
        sound_receipts::grouped(input,"numbered_terrain","terrain",[&](const json& cue){
            const int terrain=cue.at("terrain");
            const string observation=terrain<0?"步收到相互冲突的心跳私信，地形待定。":
                string("步的")+(terrain?"啪嗒声":"树丛声")+"被心跳掩盖。";
            analysis["facts"].push_back({{"text","第 "+to_string(int(cue.at("round")))+" 回合本人第 "+
                to_string(int(cue.at("step")))+" "+observation},{"evidence_seq",cue.at("evidence_seq")}});
            if(cue.at("source")==input.value("cursor",0)-1 && cue.at("move")<cue.at("source"))
                analysis["terrainReceipt"]={{"source",cue.at("source")},{"move",cue.at("move")},{"actor",record.pid},
                    {"round",cue.at("round")},{"step",cue.at("step")}};
        });
    };
    if(input.value("map_only",false)){
        auto analysis=explain(record,pool,ensemble,empty);
        addSounds(analysis);
        return {{"mapOnly",true},{"analysis",move(analysis)}};
    }
    auto tacticalInput=originalInput(input);
#ifdef KUANSONG_REFEREE_SCORE
    tacticalInput["compare_finish"]=input.value("compare_finish",false);
#endif
    json result=frozenDecision(tacticalInput);
    auto analysis=explain(record,pool,ensemble,result.at("knowledge"));
    addSounds(analysis);
    analysis["calculation"]=result.at("calculation");
    if(result.contains("stopComparison")){
        analysis["stopComparison"]=result.at("stopComparison");
        result.erase("stopComparison");
    }
    analysis["mapSource"]="宽松 C++ 按本席可见前缀复算";
    const bool complete=record.fromStart && !record.recovery && !ensemble.pruned && ensemble.valid && !ensemble.states.empty();
    const bool together=record.round>1 && complete && all_of(ensemble.states.begin(),ensemble.states.end(),
        [](const State& s){return s.phase[0]==0 && s.phase[1]==0 && s.pos[0]==s.pos[1];});
    Planner mapPlanner(pool,record,ensemble);
    const int turnBudget=input.value("extended_turn",false)?24:12;
    auto route=input.value("allow_batch",false) && !together?mapPlanner.confirmedRoute(turnBudget):pair<string,bool>{};
    const auto& legal=input.at("legal_actions");
#ifdef KUANSONG_ISLAND
    array<double,5> islandFinish{};
#endif
#ifdef KUANSONG_ROUTE_AUDIT
    json audit={{"round",record.round},{"requests",record.requests},{"valid",ensemble.valid},
        {"from_start",record.fromStart},{"recovery",record.recovery},{"together",together},{"route",route.first},
        {"base",result.at("action")},{"base_reason",result.at("reason")},
        {"score_rows",analysis["calculation"]["rows"]},{"stages",analysis["calculation"]["stages"]}};
    array<double,4> audible{},visitedLoud{},warp{},open{};
    double transit=0;
    for(const auto& sample:ensemble.samples) {
        const auto& w=ensemble.states[sample.state];
        const double wt=sample.weight*mapPlanner.scale;
        const int p=w.pos[0], ph=w.phase[0];
        transit+=wt*(ph!=0);
        for(int d=0;d<4;++d){
            int q=step(p,d);
            if(ph) q=ph==2?p:place(slot(p),pool.tile(sample.layout.id[slot(p)],p).portal);
            else if(!Pool::pass(pool.wallType(w,sample.layout.id[slot(p)],sample.layout.id[slot(q)],p,d),record.dash==d))continue;
            open[d]+=wt;
            const int g=pool.tile(sample.layout.id[slot(q)],q).ground;
            const bool loud=ph!=2 && (g==2 || g==3 || g==7);
            audible[d]+=wt*loud;
            visitedLoud[d]+=wt*(loud && (w.seen[0][slot(q)]&(1<<loc(q))));
            warp[d]+=wt*(ph==0 && g==3);
        }
    }
    audit["audible"]=audible;audit["visited_loud"]=visitedLoud;audit["portal_entry"]=warp;
    audit["open"]=open;audit["in_transit"]=transit;
#endif
#ifdef KUANSONG_LONG_TURN
    if(input.value("rolling_finish",false) && !together && route.first.empty() &&
       record.round>1 && record.requests>=7 && record.requests<turnBudget &&
       ensemble.valid>=24 && record.fromStart && !record.recovery) {
        BeliefSearch belief(mapPlanner);
        EndSearch finish(belief);
        finish.horizon=min(11,turnBudget-record.requests);
        finish.run();
#ifdef KUANSONG_ISLAND
        islandFinish=finish.value;
#endif
        int best=int(max_element(finish.value.begin(),finish.value.end())-finish.value.begin());
        const auto incumbent=result.at("action").get<string>();
        const auto action=find(labels.begin(),labels.end(),incumbent);
#ifdef KUANSONG_ROUTE_AUDIT
        audit["finish_values"]=finish.value;
#endif
        double threshold=.35, improvement=.14;
#ifdef KUANSONG_ARCHIPELAGO
        // Once the old horizon is spent, passing gives away remaining moves.
        // Lower the hurdle only for continuing an otherwise abandoned route.
        if(incumbent=="停止" && record.requests>=10){
            threshold-=.045*archipelago::finish;
            improvement-=.018*archipelago::finish;
        }
#endif
        if(best<4 && action!=labels.end() && finish.value[best]>threshold &&
           finish.value[best]>finish.value[action-labels.begin()]+improvement){
            result["action"]=labels[best];
            result["reason"]="当回合仍有行动时间，多张相容图的逃生或捕捉路线共享这一步，走后再核对回执。";
        }
    }
#endif
#ifdef KUANSONG_ISLAND
    if(!together && route.first.empty()) islandDecision(mapPlanner,result,turnBudget,islandFinish);
#endif
#if defined(KUANSONG_OUTCOME_FINISH) || defined(KUANSONG_OUTCOME_CONSENSUS)
    if(!together && route.first.empty())
        earlyOutcomeFinish(mapPlanner,turnBudget-record.requests,result,analysis["calculation"]);
#endif
#ifdef KUANSONG_GATE_RETURN
    if(!together && route.first.empty())
        considerGateReturn(mapPlanner,turnBudget-record.requests,result,analysis["calculation"]);
#endif
#ifdef KUANSONG_TRAIL_FINISH_207
    if(!together && route.first.empty() && result.at("action")=="停止"){
        const int d=trailFinish(mapPlanner,turnBudget-record.requests);
        if(d>=0 && find(legal.begin(),legal.end(),labels[d])!=legal.end()){
            result["action"]=labels[d];
            result["reason"]="多份相容布局支持复走对方上一回合的末段抵达目标，先走一步，再根据回执判断。";
        }
    }
#endif
#ifdef KUANSONG_CONTACT_207
    if(!together && route.first.empty() && find(legal.begin(),legal.end(),"停止") != legal.end()
       && holdLikelyContact(ensemble,result.at("action").get<string>())) {
        result["action"]="停止";
        result["reason"]="多份符合本席回执的布局显示目标在当前格，继续这一步容易走过目标，停步检查捕捉。";
    }
#endif
#ifdef KUANSONG_QUIET_CONTINUATION
    if(!together && route.first.empty())
        considerQuietContinuation(mapPlanner,turnBudget-record.requests,legal,result,analysis["calculation"]);
#endif
    if(together && find(legal.begin(),legal.end(),"停止")!=legal.end()){
        result["action"]="停止";
        result["reason"]="所有相容状态中双方都在当前格，停止即可点杀。";
        analysis["calculation"]["stages"].push_back({{"name","同格核验"},{"action","停止"},{"reason",result["reason"]}});
    }else if(!route.first.empty() && find(legal.begin(),legal.end(),route.first.substr(0,3))!=legal.end()){
        string reason=route.second?"所有相容状态中，该路线抵达逃生舱。":"所有相容状态中，该路线抵达对手所在格。";
        if(!route.second){
            const auto wall=mapPlanner.captureEndingWall(route.first,turnBudget);
            if(!wall.empty()){
                route.first+=wall;
                reason+="末方向有确定的墙，撞墙即在目标格结束行动并点杀。";
            }
        }
        analysis["calculation"]["stages"].push_back({{"name",route.first.size()>3?"确定终点的合并发令":"确定终点的通路核验"},{"action",route.first},{"reason",reason}});
        result["reason"]=reason;
        result["action"]=route.first;
    }
#ifdef KUANSONG_ROUTE_AUDIT
    audit["selected"]=result["action"];
    std::cerr << audit.dump() << '\n';
#endif
    result["analysis"]=move(analysis);
    if(input.value("estimate_settlement",false)) {
        int next=-1;
        result["settlement_equity"]=sampledSettlement(ensemble,input.value("compare_settlement_step",false)?&next:nullptr);
        if(next>=0)result["settlement_step"]=next;
    }
    result["memory_schema"]="astra-seat-v1";
    result.erase("calculation");
    result.erase("knowledge");
    return result;
}
