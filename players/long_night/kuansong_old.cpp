#include "kuansong_old/history.hpp"
#include "kuansong_old/forecast.hpp"
#include <cstdint>
#include <iostream>
#include <limits>

namespace {
using nlohmann::json;
using namespace kuansong_old;
const std::array<std::string,5> names{"上","下","左","右","停止"};
// SHA256("legacy-replay|" + dir).readUInt32BE(0), old journal seed fallback.
constexpr uint32_t opening_ties[]{0xfae3b795,0x1e79162a,0x809c6bab,0xf9307b78,0xee778e5f};

json decide(const json& v) {
    auto history=kuansong_old_history::read(v);
    Point from{history.row,history.col};
    auto& walls=history.observed_walls;
    if(v.contains("walls")&&v.at("walls").is_string())
        walls[from]=v["walls"].get<std::string>();
    Pool pool;
    for(const auto& id:v.value("block_pool",json::array()))pool.insert(id.get<std::string>());
    auto board=infer(pool,walls);
    std::optional<std::array<Forecast,4>> forecast;
    bool opening=history.round==1&&v.value("step",0)==0;
    const int last=history.directions.empty()?-1:history.directions.back();
    bool heart=false,heard=false;
    for(const auto& o:v.at("observations"))for(const auto& part:o.at("parts")){
        const auto t=part.value("text","");
        if(t.find("巨大的心跳声响彻")!=std::string::npos)heart=true;
        if(t.find("沙沙")!=std::string::npos||t.find("啪嗒")!=std::string::npos)heard=true;
    }
    int step=v.value("step",0)+1;
    bool quiet=heart&&step<=19&&step%3==1;
    std::set<int> repeated;
    for(int d=0;d<4;++d){
        auto i=history.permanent_edges.find({from,d});
        if(i!=history.permanent_edges.end()&&i->second)repeated.insert(d);
    }
    if(v.contains("exits")&&v["exits"].is_number_integer()){
        auto report=walls.find(from);
        forecast=local_forecast(pool,v["exits"].get<int>(),report==walls.end()?"":report->second,
                                &board,from,opening,last,quiet,heard||(!heart&&pool.count("51")&&step<=19&&step%3==1),repeated,v["exits"]!=0);
    }
    auto distances=frontiers(board,walls,history.visited);
    std::set<Point> escape, prey;
    bool exits=!v.contains("exits")||v["exits"]!=0;
    for(int r=0;r<9;++r)for(int c=0;c<9;++c)
        if(exits&&!history.visited.count({r,c})&&board[r*9+c].types==std::set<std::string>{"EXIT"})
            escape.insert({r,c});
    if(history.round>1&&history.enemy_sound)prey.insert(*history.enemy_sound);
    const bool captured=prey.count(from);
    json options=json::array(),rejected=json::array();
    double best=-std::numeric_limits<double>::infinity();
    uint32_t best_tie=UINT32_MAX;
    int chosen=-1;
    std::string expected;
    bool loop_blocked = false;
    bool all_closed=true;
    for(int d=0;d<4;++d) all_closed&=edge(board,walls,from,d)==1;
    for(int d=0;d<5;++d) {
        bool stop=d==4;
        Point to=stop?from:next(from,d);
        int state=stop?0:edge(board,walls,from,d);
        const auto& kinds=board[index(from)].kinds[d%4];
        bool solid=!kinds.empty()&&std::all_of(kinds.begin(),kinds.end(),[](int k){return k==1||k==3;});
        auto observed=history.permanent_edges.find({from,d});
        if(observed!=history.permanent_edges.end()){
            if(state<0||!observed->second)state=observed->second?0:1;
            if(!observed->second)solid=true;
        }
        bool finish_wall=state==1&&solid&&(all_closed||captured);
        if((stop&&!captured&&!all_closed)||(state==1&&!finish_wall)){
            rejected.push_back({{"action",names[d]},{"reason",stop?"当前没有合法停止条件":"已知不可通行"}});
            continue;
        }
        if (!stop && history.progress.would_repeat(from,d)) {
            loop_blocked = true;
            rejected.push_back({{"action", names[d]},
                                {"reason", "本回合相同位置与来向已重复走这条边，期间没有获得新线索。"}});
            continue;
        }
        const auto& types=board[index(to)].types;
        const bool uncertain=state<0;
        bool sounds=types.empty();
        for(auto t:{"GRASS","WATER","PORTAL","BERRY","TRAP","ONEWAYPORTAL"})
            sounds|=types.count(t)>0;
        bool hit=finish_wall;
        bool win_escape=exits&&!stop&&!hit&&!uncertain&&escape.count(to);
        bool repeat=observed!=history.permanent_edges.end()&&observed->second;
        double cost=win_escape?0:-(stop?0:hit||uncertain?2:1)-int(repeat);
        if(sounds&&!quiet&&!hit&&!stop)cost-=heard?18:4;
        if(!win_escape&&(stop||hit||uncertain||types.count("TRAP")))cost-=6;
        if(!stop&&!hit){
            if(types.count("TRAP")||types.count("HEAT"))cost-=9;
            else if(types.count("PORTAL"))cost-=4;
        }
        double access=stop||hit?0:3*(std::pow(.65,distances[index(to)])-std::pow(.65,distances[index(from)]));
        double revisit=0;
        if(!stop&&!hit&&history.round_visited.count(to)){
            revisit-=4;
            revisit+=passive_penalty(board,walls,from,history.visited,history.directions,d);
        }
        double chase=0,exit_score=0;
        if(!stop&&!hit){
            chase=route_value(board,walls,from,d,prey);
            exit_score=route_value(board,walls,from,d,escape);
        }
        double win=std::max({win_escape?100.:0.,captured&&(stop||hit)?100.:0.,chase,exit_score});
        if(forecast&&!stop&&!hit){
            const auto& f=(*forecast)[d];
            cost=f.expected_cost;access=access*f.pass+6*f.exit_info;
            win=std::max(win,f.win);
            bool fresh=!history.visited.count(to);
            if(fresh&&!f.forced_terrain&&f.terrain_outcomes>1){
                double information=(quiet?3:8)*(f.possible_exit_block?1.:.2);
                access+=.45*information;
                if(f.audible>0&&!quiet&&!heard&&!pool.count("51"))cost-=4*f.audible;
            }
        }
        double score=cost+access+revisit+win;
        options.push_back({{"action",names[d]},{"score",score}});
        uint32_t tie=history.round==1&&v.value("step",0)==0?opening_ties[d]:uint32_t(d);
        if(score>best||(score==best&&tie<best_tie)){
            chosen=d;best=score;best_tie=tie;
            expected=captured&&(stop||hit)?"结束行动以捕捉同格目标":chase>0&&chase>=exit_score?"接近已定位目标":
                exit_score>0?"接近已确认逃生舱":hit||stop?"结束当前行动轮":"探索并更新位置及地形证据";
        }
    }
    if(chosen<0){
        chosen=4;expected=loop_blocked?"剩余可行动作会继续循环，结束当前行动轮。":"无可通行方向，结束当前行动轮";
        options.push_back({{"action",names[4]},{"score",0}});
        rejected.erase(std::remove_if(rejected.begin(),rejected.end(),[](const json& r){return r.at("action")=="停止";}),rejected.end());
    }
    return {{"version",1},{"action",names[chosen]},{"event_id",v.at("event_id")},
        {"trace",{{"candidates",options},{"rejected",rejected},{"evidence",{v.at("event_id")}},{"expected",expected}}}};
}
}
int main() {
    try {
        for(std::string line;std::getline(std::cin,line);)
            std::cout<<decide(json::parse(line)).dump()<<std::endl;
    } catch(const std::exception& e) {std::cerr<<e.what()<<std::endl;return 2;}
}




