#include <algorithm>
#include <array>
#include <bit>
#include <bitset>
#include <charconv>
#include <cmath>
#include <iostream>
#include <limits>
#include <map>
#include <numeric>
#include <optional>
#include <set>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>
#ifdef KUANSONG_ARCHIPELAGO
#include "archipelago.hpp"
#endif
#ifdef KUANSONG_FIELD_SPARRING
#include "field-turn-prior.hpp"
#endif
#include "kuansong_old/catalog.hpp"
#include "kuansong_11_23_native/numbered-sounds.hpp"
#ifdef KUANSONG_OBSERVED_STOPS
#include "duel_handover.hpp"
#endif

namespace {
#ifndef KUANSONG_TRAITS
#define KUANSONG_TRAITS 0
#endif
constexpr bool capture_window = KUANSONG_TRAITS & 1;
constexpr bool escape_routes = KUANSONG_TRAITS & 2;
constexpr bool table_margin = KUANSONG_TRAITS & 4;
constexpr bool frontier_value = KUANSONG_TRAITS & 8;
constexpr bool coin_stakes = KUANSONG_TRAITS & 16;
constexpr bool trap_capture = KUANSONG_TRAITS & 32;
constexpr bool pursuit_paths = KUANSONG_TRAITS & 64;
constexpr bool duel_intercept = KUANSONG_TRAITS & 128;
constexpr bool guard_duel_settlement = KUANSONG_TRAITS & 4096;
constexpr bool follow_short_intercept = KUANSONG_TRAITS & 8192;
constexpr bool score_by_overlap = KUANSONG_TRAITS & 16384;
constexpr bool protected_scout = KUANSONG_TRAITS & 32768;
constexpr bool seek_wall_handover = KUANSONG_TRAITS & 65536;
constexpr bool race_to_settle = KUANSONG_TRAITS & 131072;
constexpr bool selective_wall_stop = KUANSONG_TRAITS & 262144;
constexpr bool mask_portal_exit = KUANSONG_TRAITS & 524288;
constexpr bool tactical_handover = KUANSONG_TRAITS & 1048576;
constexpr bool pursue_exit = KUANSONG_TRAITS & 2097152;
constexpr bool capture_on_handover = KUANSONG_TRAITS & 4194304;
constexpr bool avoid_audible_step = KUANSONG_TRAITS & 8388608;
constexpr bool compare_frontiers = KUANSONG_TRAITS & 33554432;
#ifdef KUANSONG_EXPECTED_PAYOUT
constexpr bool expected_payout=true;
#else
constexpr bool expected_payout=false;
#endif
#ifdef KUANSONG_SPAWN_TRACKING
constexpr bool spawn_tracking=true;
#else
constexpr bool spawn_tracking=false;
#endif
#ifdef KUANSONG_PARAMETERS
struct Policy {
    double capture, caution, pod, exploration, discount, intercept;
};
constexpr Policy policy{KUANSONG_PARAMETERS};
#endif
using nlohmann::json;
using kuansong_old::Block;
using kuansong_old::Cell;
using Grid = std::array<double,81>;
const std::array<std::string,5> names{"上","下","左","右","停止"};
constexpr int dr[]{-1,1,0,0}, dc[]{0,0,-1,1};
int wrap(int v) { return (v % 9 + 9) % 9; }
int move(int p,int d) { return wrap(p/9+dr[d])*9+wrap(p%9+dc[d]); }
int bearing(int from,int to) {
    int dy=wrap(to/9-from/9+4)-4, dx=wrap(to%9-from%9+4)-4;
    return 4+3*((dy>0)-(dy<0))+(dx>0)-(dx<0);
}
int number(const std::string& text,std::string_view marker,int fallback=-1) {
    auto pos=text.find(marker);
    if(pos==text.npos)return fallback;
    int value;
    auto result=std::from_chars(text.data()+pos+marker.size(),text.data()+text.size(),value);
    return result.ec==std::errc{}?value:fallback;
}
struct Message {
    std::string text;
    std::vector<std::string> mentions;
    bool public_message;
    int round, actor;
};
#ifdef KUANSONG_SCORE_BOUND_207
#include "quiet_score_bound.hpp"
#endif
enum Ground {unknown,quiet,grass,wet,trap};
Ground ground(const std::string& text) {
    if(text.find("移动进入【树丛】")!=text.npos)return grass;
    if(text.find("移动发出【啪嗒声】")!=text.npos)return wet;
    if(text.find("移动触发【陷阱】")!=text.npos)return trap;
    if(text.find("心跳声响彻")!=text.npos)return unknown;
    return quiet;
}
Ground ground(const Cell& cell) {
    if(cell.terrain=="GRASS"||cell.terrain=="BERRY")return grass;
    if(cell.terrain=="WATER"||cell.terrain=="PORTAL"||cell.terrain=="ONEWAYPORTAL")return wet;
    if(cell.terrain=="TRAP")return trap;
    return quiet;
}
struct Seen {
    int visits=0;
    Ground terrain=unknown;
#ifdef KUANSONG_TRAP_PHASE
    bool confirmed_trap=false;
    int last_entry_round=0;
#endif
    std::array<int,4> edge{-1,-1,-1,-1}; // 0 closed, 1 open
#ifdef KUANSONG_MOMENTUM
    std::array<int,4> walking{-1,-1,-1,-1},sprinting{-1,-1,-1,-1};
#endif
    std::array<int,4> wall_report{-1,-1,-1,-1};
};
struct Motion {
    int actor,from,direction;
    bool hit;
    Ground terrain;
    int sound;
    bool reset;
    bool excluded=false;
};
struct SelfStep {int position;Ground terrain;bool hit;int direction,round,number;};
struct Passage {int start=-1,offset=12;};
struct PublicScore {
    int position=40,coins=0;
    std::bitset<81> explored;
    std::array<int,81> first_entry{};
    double estimate() const {
#ifdef KUANSONG_MULTIPLAYER_207
        const int n=int(explored.count());
        const int cell_points=4*std::min(n,3)+3*std::clamp(n-3,0,3)
            +2*std::clamp(n-6,0,3)+std::clamp(n-9,0,11);
        // The public trace supplies relative coordinates. Marginalize the
        // unknown 3x3 block origin, with a neutral prior on first arrival.
        int blocks=0;
        for(int dy=0;dy<3;++dy)for(int dx=0;dx<3;++dx){
            std::bitset<9> visited;
            for(int p=0;p<81;++p)if(explored[p]){
                const int row=(p/9+dy)%9, col=(p%9+dx)%9;
                visited.set((row/3)*3+col/3);
            }
            blocks+=int(visited.count());
        }
        return cell_points+3.5*blocks/9.+30*coins;
#else
        return 1.8*explored.count()+30*coins;
#endif
    }
};
struct State {
    int self=-1,count=0,position=40,round=1,last=-1,exits=0,escaped=0,target=-1,hunter=-1;
    bool at_birth=true;
    std::array<Seen,81> board{};
    std::set<int> out;
    std::map<int,PublicScore> scores;
#ifdef KUANSONG_TABLE_LEDGER
    std::map<int,int> public_bonus;
#endif
    std::set<int> voluntary;
#ifdef KUANSONG_FUTURE_STOPS
    std::map<int,int> past_turns,past_stops;
#endif
    bool score_continuous=true;
#ifdef KUANSONG_SCORE_BOUND_207
    int quiet_lead_floor=0;
#endif
#ifdef KUANSONG_RULE_207
    bool moved_this_round=false;
#endif
    std::vector<Motion> motions;
    std::vector<SelfStep> own_steps;
#ifdef KUANSONG_TEMPO_RACE
    int last_rival_steps=0;
#endif
    int conflicts=0;
    bool heartbeat=false;
#if defined(KUANSONG_SOUND_BEARINGS) || defined(KUANSONG_ARCHIPELAGO)
    bool used_first_sound=false;
    int last_audible=-1;
#endif
    int last_voluntary_round=0;
    std::array<int,81> turn_visits{};
#ifdef KUANSONG_OBSERVED_STOPS
    reviewed_duel::StopHistory stop_history;
#endif
#if defined(KUANSONG_DISCLOSED_HANDOVER) || defined(KUANSONG_FIELD_LISTENER)
    std::array<int,2> audible_positions{-1,-1};
#endif

    void set_edge(int p,int d,int value){
#ifdef KUANSONG_MOMENTUM
        const int q=move(p,d);
        auto& near=last==d?board[p].sprinting:board[p].walking;
        auto& far=last==d?board[q].sprinting:board[q].walking;
        if(near[d]>=0 && near[d]!=value)++conflicts;
        near[d]=far[d^1]=value;
#else
        if(board[p].edge[d]>=0 && board[p].edge[d]!=value)++conflicts;
#endif
        board[p].edge[d]=board[move(p,d)].edge[d^1]=value;
    }
    void reset(){
        board={};position=40;last=-1;motions.clear();own_steps.clear();conflicts=0;turn_visits={};at_birth=false;
#ifdef KUANSONG_FIELD_LISTENER
        audible_positions={-1,-1};
#endif
#ifdef KUANSONG_SOUND_BEARINGS
        last_audible=-1;
#endif
        board[position].visits=1;
    }
    int neighbor(int stride) const {
        for(int offset=1;offset<count&&self>=0;++offset){
            int seat=(self+count+offset*stride)%count;
            if(!out.contains(seat))return seat;
        }
        return -1;
    }
    double score_estimate(int seat) const {
        auto it=scores.find(seat);
        return it==scores.end()?0.:it->second.estimate();
    }
#ifdef KUANSONG_OBSERVED_STOPS
    bool duel_stops_can_continue() const {
#ifdef KUANSONG_RULE_207
        return moved_this_round;
#else
#ifdef KUANSONG_FIELD_WALKED_STOPS
        if(last>=0 && stop_history.first_walked_and_stopped())return true;
#endif
        return stop_history.continued_after_same_stops(last>=0);
#endif
    }
#endif
    std::optional<double> settlement_margin() const {
#ifdef KUANSONG_RULE_207
        if(moved_this_round)return {};
#endif
        if(!score_continuous || !out.empty() || count<2 || self!=count-1 ||
           int(voluntary.size())!=count-1 || voluntary.contains(self))return {};
#ifdef KUANSONG_OBSERVED_STOPS
        if(count==2 && duel_stops_can_continue())return {};
#endif
        double opponent=0;
        for(int seat=0;seat<count;++seat)if(seat!=self)opponent=std::max(opponent,score_estimate(seat));
        if constexpr (table_margin) {
            double total=0.;
            for(int seat=0;seat<count;++seat)if(seat!=self)total+=score_estimate(seat);
            return score_estimate(self)-total/(count-1);
        }
        return score_estimate(self)-opponent;
    }
};
State read(const json& v,Passage passage={},int last_own_step=-1) {
    State state;
    std::map<std::string,int> seats;
    std::vector<Message> messages;
    std::map<std::tuple<int,int,int>,int> sounds;
    std::map<std::pair<int,int>,Ground> masked_steps;
    int active=-1,round=1;
    int successful_steps=0;
    for(const auto& obs:v.at("observations")){
        Message m{{},{},obs.at("scope")=="public",round,active};
        std::string previous;
        for(const auto& part:obs.at("parts")){
            if(part.contains("mention")){
                const std::string id=part.at("mention");
                m.mentions.push_back(id);
                auto bracket=previous.rfind('[');
                int seat=bracket==std::string::npos?-1:number(previous.substr(bracket),"[");
                if(m.public_message && seat>=0 && (previous.ends_with("号：")||previous.ends_with("号:")))seats[id]=seat;
                m.text+="@"+id;
            }else {
                auto fragment=part.value("text","");
                // A numbered mention ends in "]". Normalize both numbered and bare mentions.
                if(previous.empty()&&!m.mentions.empty()&&fragment.starts_with("] "))fragment.erase(0,1);
                m.text+=fragment;
            }
            previous=part.value("text","");
        }
        if(m.public_message){
            if constexpr (mask_portal_exit || avoid_audible_step) {
                if(m.text.find("巨大的心跳声响彻了整个迷宫")!=m.text.npos)state.heartbeat=true;
            }
            round=number(m.text,"主阶段 >> 第 ",round);
            state.count=number(m.text,"本局游戏人数为 ",state.count);
#ifdef KUANSONG_OBSERVED_STOPS
            if(state.count==2)state.stop_history.observe(round,m.text);
#endif
            if(m.text.find("在公屏选择方向")!=m.text.npos && !m.mentions.empty()&&seats.count(m.mentions.front()))
                active=seats.at(m.mentions.front());
        }else{
            if constexpr (mask_portal_exit || avoid_audible_step) {
                if(m.text.starts_with("[第 ") && m.text.find("声响被巨大的心跳声掩盖")!=m.text.npos)
                    masked_steps[{round,number(m.text,"[第 ")}]=ground(m.text);
            }
            int emitter=number(m.text,"["),step=number(m.text,"号(第");
            int dir=sound_receipts::direction(m.text);
            if(emitter>=0 && step>0 && dir>=0)sounds[{round,emitter,step}]=dir;
        }
        m.round=round;m.actor=active;
        messages.push_back(std::move(m));
    }
    const std::string self=v.at("seat");
    if(seats.count(self))state.self=seats.at(self);
    for(const auto& [_,seat]:seats)state.count=std::max(state.count,seat+1);
    state.round=v.value("round",round);
#ifdef KUANSONG_SCORE_BOUND_207
    if(state.self==0 && state.count==2 && v.value("step",-1)==0 && v.value("block_pool",json::array()).size()==16)
        state.quiet_lead_floor=quietLeadFloor(messages,state.round);
#endif
    state.exits=v.contains("exits")&&v["exits"].is_number_integer()?v["exits"].get<int>():state.count/2;
    state.board[state.position].visits=1;
    std::map<int,int> last_round;
    std::set<int> ended_by_capture;
    int target_stride=-1;
    // Number steps from the most recent random relocation, including collisions.
    int steps_after_reset=0;
    int last_reset_id=-1;
    for(const auto& m:messages){
        if(m.text.find("被随机传送至地图其他地方")==m.text.npos)continue;
        if(m.text.find("@"+self+" 被随机传送")!=m.text.npos ||
           (m.text.find("首轮玩家保护")!=m.text.npos &&
            (m.actor==state.self || m.text.find("@"+self+" 被捕捉")!=m.text.npos)))
            last_reset_id=int(&m-messages.data());
    }
    for(const auto& m:messages){
        const auto& t=m.text;
        if(!m.public_message){
            bool in_transit=passage.start>=0 && int(&m-messages.data())>last_reset_id &&
                            (steps_after_reset==passage.start+1 || steps_after_reset==passage.start+2);
            if(!in_transit && t.find("四周墙壁")!=t.npos){
                auto pos=t.find("分别是：");
                if(pos!=t.npos)pos=t.find_first_not_of(" \t\r\n",pos+std::string_view("分别是：").size());
                const auto mask=pos==t.npos ? std::string{} : t.substr(pos);
                if(mask.size()>=12)for(int d=0;d<4;++d){
                    auto ch=mask.substr(d*3,3);
                    if(ch=="墙"||ch=="空"){
                        int value=ch=="空",p=state.position,q=move(p,d);
                        if(state.board[p].wall_report[d]>=0&&state.board[p].wall_report[d]!=value)++state.conflicts;
                        state.board[p].wall_report[d]=state.board[q].wall_report[d^1]=value;
                    }
                }
            }
            continue;
        }
        if(t.find("捕捉目标变更为下家")!=t.npos)target_stride=1;
        if constexpr (mask_portal_exit) {
            if(t.find("玩家本回合的完整行动轨迹")!=t.npos && t.find("(停止)")!=t.npos &&
               number(t,"[")==state.self)state.last_voluntary_round=m.round;
        }
        if(t.find("玩家本回合的完整行动轨迹")!=t.npos && m.round==state.round && t.find("(停止)")!=t.npos){
            int id=number(t,"[");
            if(id>=0)state.voluntary.insert(id);
        }
#ifdef KUANSONG_FUTURE_STOPS
        if(m.round<state.round && t.find("玩家本回合的完整行动轨迹")!=t.npos) {
            const int id=number(t,"[");
            if(id>=0 && id<state.count) {
                ++state.past_turns[id];
                if(t.find("(停止)")!=t.npos)++state.past_stops[id];
            }
        }
#endif
        if(t.find("金币公示")!=t.npos)for(const auto& [id,seat]:seats){
            auto pos=t.find("@"+id+" 获得了 ");
            if(pos!=t.npos){
                auto line=t.substr(pos,t.find('\n',pos)-pos);
                state.scores[seat].coins=number(line,"当前共持有 ",state.scores[seat].coins);
            }
        }
        if(t.find("在公屏选择方向")!=t.npos){
            last_round[m.actor]=m.round;
            ended_by_capture.erase(m.actor);
#ifdef KUANSONG_TEMPO_RACE
            if(m.actor>=0 && m.actor!=state.self)state.last_rival_steps=0;
#endif
            if(m.actor==state.self){
                state.last=-1;state.turn_visits={};++state.turn_visits[state.position];
#if defined(KUANSONG_DISCLOSED_HANDOVER) || defined(KUANSONG_FIELD_LISTENER)
                state.audible_positions={-1,-1};
#endif
#ifdef KUANSONG_SOUND_BEARINGS
                state.last_audible=-1;
#endif
            }
        }
        int actor=m.actor;
        if(t.starts_with("@") && !m.mentions.empty() && seats.count(m.mentions.front()))actor=seats.at(m.mentions.front());
        auto prefix=t.find("[第 ");
        if(prefix!=t.npos && actor>=0 && !ended_by_capture.contains(actor)){
            int step=number(t,"[第 ");
            // A batched public receipt may contain more than one numbered step.
            while(prefix!=t.npos){
                auto next=t.find("[第 ",prefix+1);
                std::string part=t.substr(prefix,next==t.npos?t.npos:next-prefix);
                step=number(part,"[第 ",step);
                int d=0;
                while(d<4&&part.find("向 "+names[d]+" 移动")==part.npos)++d;
                if(d<4){
                    bool hit=part.find("尝试向 ")!=part.npos;
#ifdef KUANSONG_RULE_207
                    if(!hit && last_round[actor]==state.round)state.moved_this_round=true;
#endif
                    auto terrain=ground(part);
                    if constexpr (mask_portal_exit || avoid_audible_step) {
                        if(actor==state.self && terrain==unknown) {
                            auto masked=masked_steps.find({last_round[actor],step});
                            // A heartbeat without a private terrain receipt can
                            // also cover an ordinary silent step or portal transit.
                            if(masked!=masked_steps.end())terrain=masked->second;
                        }
                    }
                    if(!hit){
                        auto& score=state.scores[actor];
                        score.position=move(score.position,d);
                        if constexpr (score_by_overlap || expected_payout) {
                            ++successful_steps;
                            if(!score.explored[score.position])
                                score.first_entry[score.position]=m.round*65536+successful_steps;
                        }
                        score.explored.set(score.position);
                    }
                    if(actor==state.self){
                        int index=steps_after_reset++;
                        bool correct=passage.start>=0 && int(&m-messages.data())>last_reset_id;
                        bool inside=correct && index==passage.start+1;
                        bool landing=correct && index==passage.start+2;
                        if(!inside && !landing)state.set_edge(state.position,d,!hit);
                        if(!hit && !inside){
                            if(landing){
                                state.position=9*wrap(state.position/9+passage.offset/5-2)+wrap(state.position%9+passage.offset%5-2);
                            }else state.position=move(state.position,d);
                            auto& tile=state.board[state.position];
                            tile.visits++;state.turn_visits[state.position]++;
                            bool changed=terrain!=unknown && tile.terrain!=unknown && tile.terrain!=terrain;
#ifdef KUANSONG_TRAP_PHASE
                            // The same trap alternates between a rustle and a forced stop.
                            if((tile.terrain==grass && terrain==trap) || (tile.terrain==trap && terrain==grass))changed=false;
                            tile.confirmed_trap|=terrain==trap;
                            tile.last_entry_round=last_round[actor];
                            if(tile.confirmed_trap && terrain==unknown)tile.terrain=grass;
#endif
                            if(changed)++state.conflicts;
                            if(terrain!=unknown)tile.terrain=terrain;
                            state.last=d;
                        }
                        state.own_steps.push_back({state.position,terrain,hit,d,last_round[actor],step});
#if defined(KUANSONG_DISCLOSED_HANDOVER) || defined(KUANSONG_FIELD_LISTENER)
                        if(!hit && part.find("请其他玩家留意私信声响信息")!=part.npos)
                            state.audible_positions={state.audible_positions[1],state.position};
#endif
#if defined(KUANSONG_SOUND_BEARINGS) || defined(KUANSONG_ARCHIPELAGO)
                        if(!hit && (terrain==grass || terrain==wet))state.used_first_sound=true;
                        if(!hit && part.find("请其他玩家留意私信声响信息")!=part.npos)state.last_audible=state.position;
#endif
                        if constexpr (mask_portal_exit) {
                            if(index==last_own_step && int(&m-messages.data())>last_reset_id) {
                                state.target=state.neighbor(target_stride);
                                state.hunter=state.neighbor(-target_stride);
                                return state;
                            }
                        }
                    }else{
#ifdef KUANSONG_TEMPO_RACE
                        if(!hit)++state.last_rival_steps;
#endif
                        auto it=sounds.find({last_round[actor],actor,step});
                        state.motions.push_back({actor,state.position,d,hit,terrain,it==sounds.end()?-1:it->second,false});
                    }
                }
                prefix=next;
            }
        }
        bool protected_turn=t.find("首轮玩家保护")!=t.npos;
        if(t.find("被捕捉！")!=t.npos){
            ended_by_capture.insert(actor);state.score_continuous=false;
        }
        if(t.find("被随机传送至地图其他地方")!=t.npos){
            for(const auto& [id,seat]:seats){
                if((protected_turn && (seat==actor || t.find("@"+id+" 被捕捉")!=t.npos))
                   || t.find("@"+id+" 被随机传送")!=t.npos){
                    if(seat==state.self){state.reset();steps_after_reset=0;}
                    else state.motions.push_back({seat,state.position,0,false,unknown,-1,true});
                }
            }
        }
        if(!protected_turn){
            for(const auto& [id,seat]:seats){
#ifdef KUANSONG_TABLE_LEDGER
                if(t.find("@"+id+" 被捕捉！")!=t.npos && !state.out.contains(seat) &&
                   m.actor>=0 && m.actor!=seat){
                    state.public_bonus[m.actor]+=100;
                    state.public_bonus[seat]-=100;
                    if(t.find("抢夺了")!=t.npos){
                        const int taken=number(t,"持有的 ",state.scores[seat].coins);
                        state.scores[m.actor].coins+=taken;
                        state.scores[seat].coins=0;
                    }
                }
#endif
                if(t.find("@"+id+" 被捕捉！")!=t.npos || t.find("@"+id+" 退出游戏")!=t.npos)state.out.insert(seat);
            }
            if(actor>=0 && t.find("已抵达【逃生舱】！")!=t.npos && state.out.insert(actor).second){
#ifdef KUANSONG_TABLE_LEDGER
                state.public_bonus[actor]+=150+50*std::min(2,state.escaped);
#endif
                ++state.escaped;
            }
            const bool ended=t.find("您选择主动停止行动")!=t.npos||t.find("移动时碰撞【墙壁】")!=t.npos;
            if(ended && !ended_by_capture.contains(actor)){
                int excluded=actor==state.self?state.neighbor(target_stride):-1;
                if(actor==state.neighbor(-target_stride))excluded=actor;
                if(excluded>=0)state.motions.push_back({excluded,state.position,0,false,unknown,-1,false,true});
            }
        }
    }
    state.target=state.neighbor(target_stride);
    state.hunter=state.neighbor(-target_stride);
    return state;
}

struct Marginal {
    double pod=0,coin=0,loud=0;
    std::array<double,4> pass{};
#ifdef KUANSONG_MOMENTUM
    std::array<double,4> hedge{};
#endif
    std::array<double,5> terrain{};
    // Portal endpoints lie in the same 3x3 template. Index by relative displacement.
    std::array<double,25> warp{};
    double portal=0;
    double stop_probability() const {
#ifdef KUANSONG_TRAP_PHASE
        return terrain[trap];
#else
        return .55*terrain[trap];
#endif
    }
};
using Map=std::array<Marginal,81>;
struct Alignment {Map cells{}; double log_weight=0;};
using Weights=std::vector<std::array<double,9>>;
using Subsets=std::array<double,512>;
// Each label appears at most once. Sum over placements into the nine slots,
// keeping separate tables for normal and exit templates.
struct Assignments {
    std::vector<size_t> labels;
    std::vector<Subsets> forward;
    int limit;
    Assignments(const std::vector<const Block*>& blocks,const Weights& w,bool exits,int count):limit(count){
        for(size_t i=0;i<blocks.size();++i)if((blocks[i]->id[0]=='E')==exits)labels.push_back(i);
        forward.resize(labels.size()+1);
        forward[0][0]=1;
        for(size_t j=0;j<labels.size();++j){
            forward[j+1]=forward[j];
            for(unsigned mask=0;mask<511;++mask){
                if(!forward[j][mask]||std::popcount(mask)>=limit)continue;
                for(unsigned free=511^mask;free;free&=free-1){
                    unsigned bit=free&-free;
                    forward[j+1][mask|bit]+=forward[j][mask]*w[labels[j]][std::countr_zero(bit)];
                }
            }
        }
    }
    double marginalize(const Assignments& other,const Weights& w,Weights& marginal) const {
        Subsets adj{};
        double partition=0;
        for(unsigned mask=0;mask<512;++mask)if(std::popcount(mask)==limit){
            adj[mask]=other.forward.back()[511^mask];
            partition+=adj[mask]*forward.back()[mask];
        }
        for(size_t j=labels.size();j-->0;){
            auto prev=adj;
            for(unsigned mask=0;mask<511;++mask){
                if(!forward[j][mask] || std::popcount(mask)>=limit)continue;
                for(unsigned free=511^mask;free;free&=free-1){
                    unsigned bit=free&-free;int slot=std::countr_zero(bit);
                    double branch=adj[mask|bit]*w[labels[j]][slot];
                    prev[mask]+=branch;
                    marginal[labels[j]][slot]+=forward[j][mask]*branch;
                }
            }
            adj=prev;
        }
        return partition;
    }
};
Map infer_layout(const State& s,const json& ids,double* likelihood) {
    std::vector<const Block*> blocks;
    std::set<std::string> pool(ids.begin(),ids.end());
    for(const auto& block:kuansong_old::catalog)
        if(pool.empty()||pool.contains(block.id))blocks.push_back(&block);
    int exit_blocks=std::count_if(blocks.begin(),blocks.end(),[](auto b){return b->id[0]=='E';});
    int exits=std::clamp(s.exits,0,8);
    if(exit_blocks<exits||int(blocks.size())-exit_blocks<9-exits){
        blocks.clear();
        for(const auto& block:kuansong_old::catalog)blocks.push_back(&block);
    }
    std::array<Alignment,9> alignments;
    for(int a=0;a<9;++a){
        auto& align=alignments[a];
        Weights weights(blocks.size()),marginals(blocks.size());
        std::array<std::array<int,9>,9> slots;
        for(int slot=0;slot<9;++slot){
            auto& indices=slots[slot];
            for(int i=0;i<9;++i)indices[i]=wrap(a/3+slot/3*3+i/3)*9+wrap(a%3+slot%3*3+i%3);
            double peak=0;
            for(size_t j=0;j<blocks.size();++j){
                auto b=blocks[j];
                bool exit=b->id[0]=='E';
                double w=1;
                for(int i=0;i<9;++i){
                    const auto& seen=s.board[indices[i]];
                    const auto& c=b->cells[i];
                    if(s.at_birth && indices[i]==40 && (exit||c.attach=="COIN"||c.terrain=="HEAT"||c.terrain=="HEART"))w*=.001;
                    if(seen.visits && c.terrain=="EXIT" && s.escaped==0)w*=.012;
#ifdef KUANSONG_TRAP_PHASE
                    if(seen.confirmed_trap) {
                        if(ground(c)!=trap)w*=.012;
                    }else if(seen.terrain==grass && ground(c)==trap) {
                        w*=.78;
                    }else
#endif
                    if(seen.terrain!=unknown && seen.terrain!=ground(c))w*=.045;
                    for(int d=0;d<4;++d){
                        if(seen.edge[d]<0 && seen.wall_report[d]<0)continue;
                        int r=i/3+dr[d],col=i%3+dc[d];
                        bool internal=r>=0&&r<3&&col>=0&&col<3;
                        int wall=c.walls[d];
                        if(internal)wall=std::max(wall,b->cells[r*3+col].walls[d^1]);
#ifdef KUANSONG_MOMENTUM
                        if(internal && wall==2 && (seen.walking[d]==1 || seen.sprinting[d]==0))w*=.04;
#endif
                        if((wall==1&&seen.edge[d]==1) || (internal&&wall==0&&seen.edge[d]==0))w*=.095;
                        if((wall==1&&seen.wall_report[d]==1)||(internal&&wall<=2&&wall!=1&&seen.wall_report[d]==0))w*=.035;
                    }
                }
                weights[j][slot]=w;peak=std::max(peak,w);
            }
            align.log_weight+=std::log(peak);
            for(auto& row:weights)row[slot]=std::max(1e-20,row[slot]/peak);
        }
        Assignments normals(blocks,weights,false,9-exits),pods(blocks,weights,true,exits);
        double sum=normals.marginalize(pods,weights,marginals);
        pods.marginalize(normals,weights,marginals);
        align.log_weight+=std::log(sum);
        for(int slot=0;slot<9;++slot){
            const auto& indices=slots[slot];
            for(size_t j=0;j<blocks.size();++j){
                double w=marginals[j][slot]/sum;
                for(int i=0;i<9;++i){
                    auto& m=align.cells[indices[i]];
                    const auto& c=blocks[j]->cells[i];
                    m.pod+=w*(c.terrain=="EXIT");m.coin+=w*(c.attach=="COIN");
                    auto g=ground(c);
                    m.terrain[g]+=w;m.loud+=w*(g==wet||g==grass);
                    if(c.terrain=="PORTAL"||c.terrain=="ONEWAYPORTAL"){
                        for(int k=0;k<9;++k){
                            auto other=blocks[j]->cells[k].terrain;
                            if(k!=i && (other=="PORTAL"||other=="ONEWAYPORTAL")){
                                int offset=(2+k/3-i/3)*5+2+k%3-i%3;
                                // A sealed exit can turn a portal into water.
                                double chance=w*(c.terrain=="PORTAL"?.9:.22);
                                m.portal+=chance;m.warp[offset]+=chance;
                                break;
                            }
                        }
                    }
                    for(int d=0;d<4;++d){
                        int r=i/3+dr[d],col=i%3+dc[d],k=c.walls[d];
                        bool internal=r>=0&&r<3&&col>=0&&col<3;
                        if(internal)k=std::max(k,blocks[j]->cells[r*3+col].walls[d^1]);
                        m.pass[d]+=w*(k==1?.01:k==3?.27:k==2?.48:internal?.99:.81);
#ifdef KUANSONG_MOMENTUM
                        if(k==2)m.hedge[d]+=w;
#endif
                    }
                }
            }
        }
    }
    double best=std::max_element(alignments.begin(),alignments.end(),[](auto& a,auto& b){return a.log_weight<b.log_weight;})->log_weight;
    double total=0;
    for(auto& a:alignments)total+=std::exp(a.log_weight-best);
    if(likelihood)*likelihood=best+std::log(total)-2.5*s.conflicts;
    Map map{};
    for(auto& a:alignments){
        double w=std::exp(a.log_weight-best)/total;
        for(int p=0;p<81;++p){
            auto& m=map[p];const auto& v=a.cells[p];
            m.pod+=w*v.pod;m.coin+=w*v.coin;m.loud+=w*v.loud;
            m.portal+=w*v.portal;
            for(int k=0;k<25;++k)m.warp[k]+=w*v.warp[k];
            for(int d=0;d<4;++d)m.pass[d]+=w*v.pass[d];
#ifdef KUANSONG_MOMENTUM
            for(int d=0;d<4;++d)m.hedge[d]+=w*v.hedge[d];
#endif
            for(int i=0;i<5;++i)m.terrain[i]+=w*v.terrain[i];
        }
    }
    for(int p=0;p<81;++p)for(int d=0;d<4;++d){
        auto& pass=map[p].pass[d];
        int hint=s.board[p].wall_report[d],observed=s.board[p].edge[d];
        if(hint==0)pass=.005;
        if(hint==1)pass=.65+.35*pass;
        if(observed==1)pass=.98;
        if(observed==0)pass=hint==1?.08:.01;
    }
#ifdef KUANSONG_TRAP_PHASE
    // Odd entries rustle. Even entries force a stop. Other players may have
    // crossed an old footprint in the intervening turns.
    for(int p=0;p<81;++p) {
        auto& m=map[p];
        const auto& seen=s.board[p];
        const double prior=m.terrain[trap];
        const double physical=seen.confirmed_trap?std::max(.97,prior):prior;
        if(physical>prior)for(double& terrain:m.terrain)terrain*=(1.-physical)/(1.-prior);
        const bool current=seen.last_entry_round==s.round;
        double primed=s.round==1?.12:.39;
        if(seen.terrain==grass)primed=current?.98:.72;
        if(seen.terrain==trap)primed=current?.02:.26;
        m.terrain[trap]=physical*primed;
        m.terrain[grass]+=physical*(1.-primed);
        m.loud=std::clamp(m.terrain[grass]+m.terrain[wet],0.,1.);
    }
#endif
    return map;
}
#ifdef KUANSONG_MOMENTUM
double approach_pass(const State& s,const Map& map,int p,int d,int previous) {
    const auto& seen=s.board[p];
    const bool dash=previous==d;
    const int observation=dash?seen.sprinting[d]:seen.walking[d];
    if(observation>=0)return observation?.98:.015;
    if(seen.wall_report[d]==0 || seen.sprinting[d]==0)return .012;
    if(seen.walking[d]==1)return .98;
    const int q=move(p,d);
    double hedge=std::max(map[p].hedge[d],map[q].hedge[d^1]);
    if(seen.walking[d]==0 && seen.wall_report[d]==1)hedge=std::max(hedge,.78);
    if(dash && seen.walking[d]==0)return .02+.94*hedge;
    if(!dash && seen.sprinting[d]==1)return .98-.95*hedge;
    return std::clamp(map[p].pass[d]+(dash?.50:-.47)*hedge,.012,.99);
}
#endif
#ifdef KUANSONG_SPAWN_TRACKING
Grid spawn_prior(const State& s,const Map& map,int actor) {
    Grid short_path{};
    short_path[40]=1.;
    for(int depth=0;depth<4;++depth) {
        Grid next=short_path;
        for(int p=0;p<81;++p)for(int d=0;d<4;++d) {
            const int q=move(p,d);
            next[q]=std::max(next[q],short_path[p]*map[p].pass[d]);
        }
        short_path=next;
    }
    const bool adjacent=s.self>=0 && ((actor+1)%s.count==s.self || (s.self+1)%s.count==actor);
    Grid mass{};
    for(int p=0;p<81;++p) {
        double no_exit=1.,one_exit=0.;
        for(double pass:map[p].pass) {
            one_exit=one_exit*(1.-pass)+no_exit*pass;
            no_exit*=1.-pass;
        }
        // Preferred spawns have at least two open edges; adjacent seats
        // start at least five path steps apart when the layout permits it.
        const double distance=adjacent?1.-.94*short_path[p]:1.;
        mass[p]=(p==40?.001:1.)*distance*(.05+std::max(0.,1.-no_exit-one_exit))*(1.-.95*map[p].pod);
    }
    const double total=std::accumulate(mass.begin(),mass.end(),0.);
    for(double& w:mass)w/=total;
    return mass;
}
#endif
Grid locate(const State& s,const Map& map,int actor) {
    Grid mass,entered{},inside{};mass.fill(1./81);
    if(actor<0){mass.fill(0);return mass;}
#ifdef KUANSONG_SPAWN_TRACKING
    if(s.at_birth && s.count>1)mass=spawn_prior(s,map,actor);
#endif
    for(const auto& m:s.motions){
        if(m.actor!=actor)continue;
        if(m.reset){
            mass.fill(1./81);entered={};inside={};
#ifdef KUANSONG_SPAWN_TRACKING
            // Random relocation normally excludes the 3x3 area around each
            // living player, including our observed position at that instant.
            for(int r=-1;r<=1;++r)for(int c=-1;c<=1;++c)
                mass[9*wrap(m.from/9+r)+wrap(m.from%9+c)]=.02/81;
            const double total=std::accumulate(mass.begin(),mass.end(),0.);
            for(double& w:mass)w/=total;
#endif
            continue;
        }
        if(m.excluded){
            double remaining=1-.995*(mass[m.from]+entered[m.from]+inside[m.from]);
            for(auto* part:{&mass,&entered,&inside}){
                (*part)[m.from]*=.005;
                for(double& p:*part)p/=std::max(.005,remaining);
            }
            continue;
        }
        Grid after{},new_entry{},new_inside{};
        for(int p=0;p<81;++p){
            int q=m.hit?p:move(p,m.direction);
            double pass=map[p].pass[m.direction];
            double likelihood=.08+.92*(m.hit?1-pass:pass);
            if(!m.hit && m.terrain!=unknown){
                double compatible=map[q].terrain[m.terrain];
                if(s.board[q].terrain!=unknown)compatible=s.board[q].terrain==m.terrain;
#ifdef KUANSONG_TRAP_PHASE
                if(s.board[q].confirmed_trap && (m.terrain==grass || m.terrain==trap))
                    compatible=.5; // Historical opponent entries can have either parity.
                else if(s.board[q].terrain==grass && m.terrain==trap)compatible=map[q].terrain[trap];
#endif
                likelihood*=.13+.87*compatible;
            }
            double weight=(mass[p]*.994+.006/81)*likelihood;
            double portal=map[q].portal;
            if(m.hit || (m.terrain!=wet && m.terrain!=unknown))portal=0;
            else if(m.terrain==wet)portal/=(.015+map[q].terrain[wet]);
            portal=std::clamp(portal,0.,.99);
            after[q]+=weight*(1-portal);
            new_entry[q]+=weight*portal;
            if(!m.hit){
                new_inside[p]+=.994*entered[p]*(m.terrain==quiet||m.terrain==unknown?1:.02);
                double exit_weight=.994*inside[p]*(m.terrain==wet||m.terrain==unknown?1:.02);
                if(exit_weight>1e-12 && map[p].portal>0){
                    for(int k=0;k<25;++k)if(map[p].warp[k]>0){
                        int to=9*wrap(p/9+k/5-2)+wrap(p%9+k%5-2);
                        after[to]+=exit_weight*map[p].warp[k]/map[p].portal;
                    }
                }
            }
        }
        double sum=0;
        for(int p=0;p<81;++p){
            if(m.sound>=0 && bearing(m.from,p)!=m.sound){
                after[p]*=.0005;new_entry[p]*=.0005;new_inside[p]*=.0005;
            }
            sum+=after[p]+new_entry[p]+new_inside[p];
        }
        for(int p=0;p<81;++p){mass[p]=after[p]/sum;entered[p]=new_entry[p]/sum;inside[p]=new_inside[p]/sum;}
    }
    for(int p=0;p<81;++p)mass[p]+=entered[p]+inside[p];
    return mass;
}

Map infer(const State& s,const json& ids,double* likelihood=nullptr) {
    auto map=infer_layout(s,ids,likelihood);
#ifdef KUANSONG_VISITED_RESOURCES
    if(!s.at_birth || !s.score_continuous || s.escaped || s.self<0)return map;
    Grid unseen;
    unseen.fill(1.);
    for(const auto& [seat,score]:s.scores) {
        if(seat==s.self || s.out.contains(seat) || score.explored.none())continue;
        // The public trajectory is a translation only while ordinary moves
        // describe all displacements. Drop ambiguous relocation/portal trails.
        Ground previous=unknown,older=unknown;
        bool continuous=true;
        for(const auto& m:s.motions)if(m.actor==seat && !m.excluded) {
            if(m.reset){continuous=false;break;}
            if(m.hit)continue;
            if(older==wet && (previous==quiet || previous==unknown) && (m.terrain==wet || m.terrain==unknown)) {
                continuous=false;break;
            }
            older=previous;previous=m.terrain;
        }
        if(!continuous)continue;
        auto location=locate(s,map,seat);
        Grid visited{};
        for(int q=0;q<81;++q)if(score.explored[q]) {
            const int dy=q/9-score.position/9,dx=q%9-score.position%9;
            for(int end=0;end<81;++end) {
                const int p=9*wrap(end/9+dy)+wrap(end%9+dx);
                visited[p]+=location[end];
            }
        }
        for(int p=0;p<81;++p)unseen[p]*=std::clamp(1.-visited[p],0.,1.);
    }
    double initial_pods=0.,remaining_pods=0.;
    for(int p=0;p<81;++p) {
        // A rival may already own a coin. An active exit would have ended
        // their movement, so surviving trails also rule out prospective pods.
        const double retained=.05+.95*unseen[p];
        map[p].coin*=retained;
        initial_pods+=map[p].pod;
        map[p].pod*=retained;
        remaining_pods+=map[p].pod;
    }
    if(remaining_pods>0.)for(auto& tile:map)tile.pod=std::min(1.,tile.pod*initial_pods/remaining_pods);
#endif
    return map;
}

#ifdef KUANSONG_INFORMATION_PROBE
// A visible step splits compatible layouts by its actual receipt. Wall
// contact spends the turn; a traversable unknown square yields information
// about terrain while preserving the option to act on it immediately.
double probe_information(const Marginal& cell,double pass) {
    const double exit=std::min(cell.terrain[quiet],cell.pod);
    const std::array<double,6> outcomes{1.-pass,pass*(cell.terrain[quiet]-exit),
        pass*cell.terrain[grass],pass*cell.terrain[wet],pass*cell.terrain[trap],pass*exit};
    double bits=0.;
    for(double p:outcomes)if(p>0.)bits-=p*std::log2(p);
    return pass*bits;
}
#endif

json tactical_action(const json& view,int direction,double score,const std::string& reason) {
    const auto& action=names[direction];
    return {{"version",1},{"event_id",view.at("event_id")},{"action",action},
            {"trace",{{"candidates",json::array({{{"action",action},{"score",score}}})},
             {"evidence",{view.at("event_id")}},{"rejected",json::array()},{"expected",reason}}}};
}

#ifdef KUANSONG_FUTURE_STOPS
std::optional<json> future_stops(const State& s,const Map& map,const json& view,int chosen) {
    if(s.self<0 || s.self>=s.count-1 || s.count<2 || !s.score_continuous || !s.out.empty() ||
       chosen<0 || chosen>4 || view.value("step",0)>=12)return {};
    const int p=s.position;
    if(chosen!=4 && map[p].pass[chosen]>.14)return {};
    for(int i=0;i<s.self;++i)if(!s.voluntary.contains(i))return {};
    double remaining_stops=1.,rival_mean=0.;
    for(int i=0;i<s.count;++i)if(i!=s.self) {
        double score=s.score_estimate(i);
        if(i>s.self) {
            const int turns=s.past_turns.contains(i)?s.past_turns.at(i):0;
            const int stops=s.past_stops.contains(i)?s.past_stops.at(i):0;
            remaining_stops*=(stops+2.)/(turns+3.);
            const double explored=s.scores.contains(i)?s.scores.at(i).explored.count():0.;
            score+=std::clamp(1.8*(explored+2.)/(turns+1.),1.,7.);
        }
        rival_mean+=score/(s.count-1);
    }
    if(remaining_stops<.16)return {};
    const double margin=s.score_estimate(s.self)-rival_mean;
    if(chosen!=4 && margin>4. && remaining_stops>.34)
        return tactical_action(view,4,margin,"前席均已主动停步，计入后席的预计探索分仍领先，保留全员主动结算的机会。");
    if(chosen!=4 || margin>=0. || -margin*remaining_stops<.8)return {};
    const auto prey=locate(s,map,s.target),hunter=locate(s,map,s.hunter);
    if(s.round>1 && prey[p]>.25)return {};
    int best=-1;
    double value=1.9;
    for(int d=0;d<4;++d) {
        const int q=move(p,d);
        const double pass=map[p].pass[d];
        if(pass<.65 || s.board[q].visits)continue;
        const double gain=pass*(1.8+24.*map[q].coin+65.*map[q].pod)
                         -.8*map[q].loud-6.*hunter[q]-1.5*(1.-pass);
        if(gain>value){best=d;value=gain;}
    }
    if(best>=0)return tactical_action(view,best,value,"后席仍能选择是否结算，依其历次收步习惯估算风险，先争取可通行的新格。");
    for(int d=0;d<4;++d)if(s.board[p].wall_report[d]==0 && s.board[p].edge[d]!=1)
        return tactical_action(view,d,remaining_stops,"预计由后席选择结算对己不利，朝已确认的墙收步，保留下回合。");
    return {};
}
#endif

#ifdef KUANSONG_PORTAL_ROUTE
template<class Value>
double landing_value(const Marginal& gate,int p,Value value) {
    if(gate.portal<.001)return 0.;
    double result=0.;
    for(int k=0;k<25;++k)if(gate.warp[k]>0.) {
        const int dest=9*wrap(p/9+k/5-2)+wrap(p%9+k%5-2);
        result+=gate.warp[k]*value(dest);
    }
    return result/gate.portal;
}
#endif

#ifdef KUANSONG_SOUND_BEARINGS
double bearing_disclosure(const State& s,const Grid& hunter,int square) {
    double cost=0.;
    for(int listener=0;listener<81;++listener) {
        const int signal=bearing(listener,square);
        // A second bearing from the same stationary listener can narrow the
        // relative alignment dramatically, especially on a row or column.
        const bool repeated=s.last_audible>=0 && bearing(listener,s.last_audible)==signal;
        const bool cardinal=signal%3==1 || signal/3==1;
        const double specificity=signal==4?2.1:cardinal?1.35:.80;
        cost+=hunter[listener]*specificity*(repeated?.18:1.);
    }
    return cost;
}

bool heart_masks(const State& s,int step) {
    return s.heartbeat && step<=19 && step%3==1;
}
#endif

#ifdef KUANSONG_SCORE_STAKES
struct ScoreStakes {double catch_gain=.72,exit_gain=.70,caught_cost=.72;};

#ifdef KUANSONG_TABLE_LEDGER
ScoreStakes ledger_stakes(const State& s){
    using Table=std::array<double,8>;
    Table raw{};
    std::bitset<8> live;
    for(int i=0;i<s.count;++i){
        raw[i]=s.score_estimate(i);
        if(auto bonus=s.public_bonus.find(i);bonus!=s.public_bonus.end())raw[i]+=bonus->second;
        live[i]=!s.out.contains(i);
    }
    auto utility=[&](const Table& scores){
        const double total=std::accumulate(scores.begin(),scores.begin()+s.count,0.);
        double spread=0.;
        for(int i=0;i<s.count;++i)spread+=std::abs(s.count*scores[i]-total);
        return 2.*(s.count*scores[s.self]-total)/(spread+s.count*(12.+30./(1.+.25*s.round)));
    };
    auto after=[&](Table scores,std::bitset<8> remaining,int escaped){
        double now=utility(scores);
#ifdef KUANSONG_NEXT_ESCAPE
        if(remaining.count()>1 && escaped<s.exits){
            const int reward=150+50*std::min(2,escaped);
            double forecast=0.;
            for(int i=0;i<s.count;++i)if(remaining[i]){
                scores[i]+=reward;
                forecast+=utility(scores);
                scores[i]-=reward;
            }
            now=.45*now+.55*forecast/remaining.count();
        }
#endif
        return now;
    };
    auto balance=[&](int seat){
        auto it=s.scores.find(seat);
        return it==s.scores.end()?0.:30.*it->second.coins;
    };
    const double base=after(raw,live,s.escaped);
    auto caught=[&](int hunter,int prey){
        auto points=raw;
        auto remaining=live;
        const double swing=100.+balance(prey);
        points[hunter]+=swing;points[prey]-=swing;
        remaining.reset(prey);
        return after(points,remaining,s.escaped);
    };
    auto escaped=raw;
    escaped[s.self]+=150+50*std::min(2,s.escaped);
    auto survivors=live;
    survivors.reset(s.self);
    return {caught(s.self,s.target)-base, after(escaped,survivors,s.escaped+1)-base,
            base-caught(s.hunter,s.self)};
}
#endif

ScoreStakes score_stakes(const State& s) {
#ifdef KUANSONG_TABLE_LEDGER
    if(s.count>=4 && s.count<=8 && s.self>=0 && s.target>=0 && s.hunter>=0)
        return ledger_stakes(s);
#endif
    if(!s.score_continuous || !s.out.empty() || s.self<0 || s.target<0 || s.hunter<0)return {};
    auto coins=[&](int seat) {
        auto it=s.scores.find(seat);
        return it==s.scores.end()?0.:30.*it->second.coins;
    };
    auto utility=[&](int other,double self_bonus,double other_bonus){
        double total=0.,own=s.score_estimate(s.self)+self_bonus;
        for(int i=0;i<s.count;++i)total+=s.score_estimate(i)+(i==s.self?self_bonus:i==other?other_bonus:0.);
        double dispersion=0.;
        for(int i=0;i<s.count;++i) {
            double raw=s.score_estimate(i)+(i==s.self?self_bonus:i==other?other_bonus:0.);
            dispersion+=std::abs(s.count*raw-total);
        }
        // Future play can still change the score vector. Temper apparent
        // saturation most strongly in early rounds with small score gaps.
        const double remaining=s.count*(12.+30./(1.+.25*s.round));
        return 2.*(s.count*own-total)/(dispersion+remaining);
    };
    const double base=utility(-1,0.,0.);
    const double catch_value=100.+coins(s.target),caught_value=100.+coins(s.self);
    return {utility(s.target,catch_value,-catch_value)-base,
            utility(-1,150.+50.*std::min(2,s.escaped),0.)-base,
            base-utility(s.hunter,-caught_value,caught_value)};
}
#endif

#ifdef KUANSONG_EXPECTED_PAYOUT
// LGTBot divides our deviation from the table average by the sum of all
// absolute deviations. At four seats, another raw point can be worth zero
// if we are already the sole seat above the mean.
std::optional<json> payout_choice(const State& s,const Map& map,const json& view,int incumbent) {
    if(s.count<2 || s.count>4 || !s.settlement_margin() || view.value("step",0)>=12)return {};
    std::array<double,4> scores{},probability{};
    double density=0.;
    for(const auto& tile:map)density+=tile.coin/81.;
    for(int seat=0;seat<s.count;++seat) {
        scores[seat]=s.score_estimate(seat);
        auto it=s.scores.find(seat);
        if(it==s.scores.end())continue;
        const int newly_visited=int(std::count_if(it->second.first_entry.begin(),it->second.first_entry.end(),
            [&](int when){return when && when/65536==s.round;}));
        probability[seat]=1.-std::pow(1.-density,newly_visited);
    }
    auto utility=[&](double extra) {
        double expectation=0.;
        for(int mask=0;mask<(1<<s.count);++mask) {
            auto outcome=scores;
            double chance=1.,total=0.;
            for(int seat=0;seat<s.count;++seat) {
                const bool coin=(mask&(1<<seat))!=0;
                chance*=coin?probability[seat]:1.-probability[seat];
                outcome[seat]+=30.*coin+(seat==s.self?extra:0.);
                total+=outcome[seat];
            }
            double deviations=0.;
            for(int seat=0;seat<s.count;++seat)deviations+=std::abs(s.count*outcome[seat]-total);
            if(deviations>1e-9)expectation+=chance*2.*(s.count*outcome[s.self]-total)/deviations;
        }
        return expectation;
    };
    const auto prey=locate(s,map,s.target);
    if(s.round>1 && prey[s.position]>.30)return {};
    const double bank=utility(0.),fresh_value=utility(1.8),gold_value=utility(31.8);
    const double exit_value=utility(150.);
    const double deferred=.62*bank-.035;
    std::array<double,5> values{};
    values[4]=bank;
    auto own=s.scores.find(s.self);
    for(int d=0;d<4;++d) {
        const int q=move(s.position,d);
        const bool fresh=own==s.scores.end() || !own->second.explored[q];
        const double pass=map[s.position].pass[d],pod=s.board[q].visits?0.:map[q].pod;
        const double gain=fresh?fresh_value+map[q].coin*(gold_value-fresh_value):bank;
        const double forced=std::min(1.,map[q].stop_probability()+map[q].portal);
        values[d]=(1.-pass)*deferred+pass*(pod*exit_value+(1.-pod)*(forced*deferred+(1.-forced)*gain));
    }
    const int best=int(std::max_element(values.begin(),values.end())-values.begin());
    if(bank>.58 && values[best]<bank+.035 && incumbent!=4)
        return tactical_action(view,4,bank,"按所有座位的原始分差换算零和收益，预期再走一步几乎不能提高结算收益。");
    if(best<4 && values[best]>bank+.085 && (incumbent<0 || incumbent>4 || values[best]>values[incumbent]+.04))
        return tactical_action(view,best,values[best],"比较四个方向与主动结算的零和收益，计入新格得分以及撞墙后延至下一回合的可能。");
    return {};
}
#endif

// An involuntary wall stop still checks capture on this square. The first
// seat can use a known wall to deny its opponent the option to settle.
std::optional<json> wall_stop(const State& s,const json& view) {
#ifdef KUANSONG_RULE_207
    if(s.moved_this_round)return {};
#endif
    if(s.count!=2 || s.self<0 || !s.out.empty() || !s.score_continuous)return {};
#ifdef KUANSONG_OBSERVED_STOPS
    if(s.self==1 && s.duel_stops_can_continue())return {};
#endif
    double lead=s.score_estimate(s.self)-s.score_estimate(1-s.self);
    if(s.self==0) {
        if(lead>=(s.round==1?14.:10.))return {};
    }else if(!s.voluntary.contains(0) || lead>=0. || (lead>=-6. && view.value("step",0)<5)) {
        return {};
    }
    const auto& here=s.board[s.position];
    for(int d=0;d<4;++d) {
        if(d==s.last || here.edge[d]==1)continue;
        if(here.wall_report[d]==0 || (here.wall_report[d]<0 && here.edge[d]==0)) {
#ifdef KUANSONG_SCORE_BOUND_207
            if(s.self==0 && s.quiet_lead_floor>0)
                return tactical_action(view,4,s.quiet_lead_floor,"按已公布的完整行动，即使把所有可能的区块首访分都算给对方，当前仍然领先，主动停止给对方结算选择。");
#endif
            return tactical_action(view,d,lead,"当前分差不足以放心结算，朝已知墙壁收步，在原格检查捕捉并保留下一回合。");
        }
    }
    return {};
}

std::optional<json> selective_handover(const State& s,const json& view,const std::string& action,
                                       const std::string& reason) {
    if(s.count!=2 || s.self<0 || !s.out.empty() || reason.find("所有相容状态")!=reason.npos)return {};
    const auto& here=s.board[s.position];
    int wall=-1;
    bool planned_collision=false;
    for(int d=0;d<4;++d) {
        bool known=here.edge[d]!=1 && (here.wall_report[d]==0 ||
                   (here.wall_report[d]<0 && here.edge[d]==0 && d!=s.last));
        if(!known)continue;
        if(wall<0 || here.edge[d]==0)wall=d; // An earlier public collision already revealed this edge.
        if(action.starts_with(names[d]))planned_collision=true;
    }
    if(wall<0 || (!planned_collision && action!="停止"))return {};
    // A voluntary incumbent stop only needs reconsideration when v33 would
    // actually replace it with a wall. Keep unrelated stop choices intact.
    if(!planned_collision && !wall_stop(s,view))return {};
    double lead=s.score_estimate(s.self)-s.score_estimate(1-s.self);
    bool contest=s.score_continuous && (s.self==0?lead<(s.round==1?8.:5.):
                                        s.voluntary.contains(0) && lead<1.);
    if(!contest) {
        if(!s.score_continuous && (s.self==0 || s.voluntary.contains(0)))return {};
        return tactical_action(view,4,lead,"当前无须借撞墙阻止结算，主动在原地收步并检查捕捉。");
    }
    bool attack=s.round>1 && (reason.find("同格")!=reason.npos || reason.find("点杀")!=reason.npos ||
                              reason.find("捕捉")!=reason.npos);
    bool under_pressure=s.self==0?lead<=1.8:lead<0.;
    if(!attack && (view.value("step",0)<4 || s.self==1)) {
        auto map=infer(s,view.value("block_pool",json::array()));
        auto hunter=locate(s,map,s.hunter);
        bool must_continue=s.self==1 && lead<0;
        double best=must_continue?-2.:1.;
        int choice=-1;
        for(int d=0;d<4;++d) {
            int q=move(s.position,d);
            double pass=map[s.position].pass[d];
            bool fresh=s.board[q].visits==0;
            if(pass<(must_continue?.62:.74) || (!fresh && !must_continue))continue;
            double score=pass*fresh*(2.+24*map[q].coin+55*map[q].pod)-
                         3.8*map[q].loud-18*hunter[q]-(1-pass)*2.;
            if(score>best){best=score;choice=d;}
        }
        if(choice>=0)return tactical_action(view,choice,best,"选择暴露风险较低的通路，保留争取探索分的机会。");
    }
    // A private wall report is more valuable to the opponent when we reveal
    // it by collision. Reserve that disclosure for a real deficit or a tie.
    if(!under_pressure || (s.self==0 && lead>0. && here.edge[wall]!=0))
        return tactical_action(view,4,lead,"当前分差容许主动收步，保留对方尚未确认的墙壁信息。");
    return tactical_action(view,wall,lead,"分差小且没有合适的新格，利用已知墙在原地收步，保留下一回合。");
}

// Entry sets subspace=2. One subsequent move stays at the entry, and the
// second lands at the paired gate. A voluntary stop leaves the counter intact.
std::optional<json> portal_timing(const State& s,const json& view,const std::string& action) {
    if(!s.heartbeat || s.own_steps.empty() || s.self<0)return {};
    int last=int(s.own_steps.size())-1,entry=last,phase=0;
    const auto& tail=s.own_steps[last];
    if(tail.hit)return {};
    if(tail.terrain==wet && tail.round==s.round && view.value("step",0)>0) {
        phase=0; // Choose exactly one direction, even if the frozen solver proposed a batch.
    }else {
        if(last==0 || (tail.terrain!=quiet && tail.terrain!=unknown))return {};
        --entry;
        const auto& previous=s.own_steps[entry];
        if(previous.hit || previous.terrain!=wet || previous.round!=tail.round ||
           previous.number+1!=tail.number)return {};
        if(tail.round==s.round && view.value("step",0)>0)phase=1;
        else if(tail.round+1==s.round && view.value("step",0)==0 && s.last_voluntary_round==tail.round)phase=2;
        else return {};
    }
    const auto& splash=s.own_steps[entry];
    // The landing produces another wet receipt but cannot immediately re-enter
    // the exit gate. This applies both at the splash and on its following step.
    if(entry>=2) {
        const auto& prior=s.own_steps[entry-2];
        const auto& transit=s.own_steps[entry-1];
        bool consecutive=splash.round==transit.round && splash.number==transit.number+1;
        bool resumed=splash.round==transit.round+1 && splash.number==1;
        if(!prior.hit && prior.terrain==wet && !transit.hit &&
           (transit.terrain==quiet || transit.terrain==unknown) && prior.round==transit.round &&
           transit.number==prior.number+1 && (consecutive || resumed))return {};
    }
    int exit_step=splash.number+2;
    if(phase!=2 && exit_step<=19 && exit_step%3==1)return {};
    if(phase!=2) {
        bool other_turn_pending=false;
        for(int i=0;i<s.count;++i)if(i!=s.self && !s.out.contains(i) && !s.voluntary.contains(i))
            other_turn_pending=true;
        if(!other_turn_pending)return {}; // The proposed stop would settle the match.
    }
    // Fit the map at the splash. The apparent following movement would put
    // ordinary water and a live portal in different coordinates.
    State at_entry=phase==0?s:read(view,{},entry);
    auto map=infer(at_entry,view.value("block_pool",json::array()));
    const auto& tile=map[at_entry.position];
    double portal=std::clamp(tile.portal/std::max(.005,tile.terrain[wet]),0.,.98);
    if(portal<.12)return {};
    int ordinary=at_entry.position;
    if(phase>0) {
        ordinary=move(ordinary,tail.direction);
        double quiet_step=std::max(.025,tile.pass[tail.direction]*map[ordinary].terrain[quiet]);
        portal/=portal+(1-portal)*quiet_step;
        if(phase==2 && view.contains("walls") && view["walls"].is_string()) {
            auto walls=view["walls"].get<std::string>();
            if(walls.find("墙")!=walls.npos)return {}; // Every reported edge is open in transit.
            if(walls=="空空空空") {
                double open=1.;
                for(double pass:map[ordinary].pass)open*=.35+.65*pass;
                portal/=portal+(1-portal)*open;
            }
        }
    }
    if(portal<(phase==0?.48:phase==1?.64:.55))return {};
    if(phase==1) {
        auto hunter=locate(at_entry,map,at_entry.hunter);
        double danger=hunter[at_entry.position];
        for(int d=0;d<4;++d)danger+=.35*tile.pass[d]*hunter[move(at_entry.position,d)];
        if(s.round>1 && danger>.24)return {};
        return tactical_action(view,4,portal,"湿地后的无声一步符合亚空间中转，暂时停止，让下回合第一步的心跳掩盖出口水声。");
    }
    int direction=-1;
    double best=-1e9;
    for(int d=0;d<4;++d) {
        int q=move(ordinary,d);
        // All directions advance a real portal. Prefer a useful, passable
        // direction on the ordinary-water branch of the same observation.
        double score=map[ordinary].pass[d]*(1.25+.5*(at_entry.board[q].visits==0)+
                     .7*map[q].pod+.45*map[q].coin-.3*map[q].loud)+.12*action.starts_with(names[d]);
        if(score>best){best=score;direction=d;}
    }
    return tactical_action(view,direction,portal,phase==0?
        "湿地回执与地图支持传送门，先单走一步核验中转；若只是水洼，该方向也可通行。":
        "上回合在疑似亚空间中转后停止，利用本回合第一步的心跳掩盖可能的出口声响。");
}

// Opponents remain stationary throughout our turn. Compare immediate capture
// with reaching that same opponent in one or two steps along passable edges.
std::optional<json> short_intercept(const State& s,const json& view,const std::string& action) {
    if(s.target<0 || s.round<=1)return {};
    bool heard=false;
    for(auto it=s.motions.rbegin();it!=s.motions.rend();++it) {
        if(it->actor!=s.target)continue;
        if(it->reset)break;
        if(it->sound>=0){heard=true;break;}
    }
    if(!heard)return {};
    auto map=infer(s,view.value("block_pool",json::array()));
    auto prey=locate(s,map,s.target);
    int first=4;
    double best=prey[s.position];
    auto consider=[&](int direction,int cell,double reach) {
        double chance=prey[cell]*reach;
        if(chance>best){best=chance;first=direction;}
    };
    for(int d=0;d<4;++d) {
        int q=move(s.position,d);
        double reach=map[s.position].pass[d];
        consider(d,q,reach);
        if(view.value("step",0)>=11)continue;
        reach*=.94*(1-map[q].portal)*(1-map[q].stop_probability())*(1-map[q].pod);
        for(int next=0;next<4;++next)if(next!=(d^1))
            consider(d,move(q,next),reach*map[q].pass[next]);
    }
    if(best<(first==4?.84:.72) || action==names[first])return {};
    return tactical_action(view,first,best,first==4?"声响和已走路线将猎物定位在当前格，收步检查捕捉。":
                           "声响和已走路线将猎物定位在两步以内，沿预计可通行的边接近，再按新回执决定。");
}

// First visits are public in each seat's own coordinate system. Enumerate
// their possible relative translations to score ties in explored-cell count.
std::optional<double> settlement_equity(const State& s,const json& pool) {
    if(!s.at_birth || s.count!=2 || s.self<0 || !s.score_continuous)return {};
    const PublicScore empty{};
    auto get=[&](int seat)->const PublicScore& {
        auto it=s.scores.find(seat);
        return it==s.scores.end()?empty:it->second;
    };
    const auto& own=get(s.self);
    const auto& other=get(1-s.self);
    auto shifted=[](int p,int offset) {
        return 9*wrap(p/9+offset/9)+wrap(p%9+offset%9);
    };
    std::array<int,81> mismatch{};
    for(int offset=0;offset<81;++offset) {
        int p=shifted(40,offset);
        for(const auto& m:s.motions)if(m.actor==1-s.self) {
            if(m.excluded){mismatch[offset]+=(p==m.from);continue;}
            if(!m.hit)p=move(p,m.direction);
            if(m.sound>=0 && bearing(m.from,p)!=m.sound)++mismatch[offset];
        }
    }
    int least=*std::min_element(mismatch.begin(),mismatch.end());
    if(least>1)return {};
    std::set<std::string> ids(pool.begin(),pool.end());
    int cells=0,coins=0;
    for(const auto& block:kuansong_old::catalog)if(ids.empty() || ids.contains(block.id))
        for(const auto& tile:block.cells){++cells;coins+=tile.attach=="COIN";}
    double chance=double(coins)/std::max(1,cells),total=0,equity=0;
    for(int offset=0;offset<81;++offset) {
        double weight=std::pow(.08,mismatch[offset]-least);
        int gap=30*(own.coins-other.coins);
        int own_fresh=0,other_fresh=0;
        for(int q=0;q<81;++q) {
            int a=own.first_entry[shifted(q,offset)],b=other.first_entry[q];
            if(a){gap+=1+(!b || a<b);own_fresh+=(a/65536==s.round && (!b || a<b));}
            if(b){gap-=1+(!a || b<a);other_fresh+=(b/65536==s.round && (!a || b<a));}
        }
        // Same-round coins are silent. Approximate the chance each player has
        // found at least one before the public end-of-round announcement.
        double no_own=std::pow(1-chance,own_fresh),no_other=std::pow(1-chance,other_fresh);
        auto sign=[](int n){return (n>0)-(n<0);};
        double up=(1-no_own)*no_other,down=no_own*(1-no_other);
        equity+=weight*((1-up-down)*sign(gap)+up*sign(gap+30)+down*sign(gap-30));
        total+=weight;
    }
    return equity/total;
}

// On the protected opening, take a short extension when the frozen player
// would hand over early and a fresh, quiet destination can build a lead.
std::optional<json> opening_extension(const State& s,const json& view) {
    int steps=view.value("step",0);
    if(s.round!=1 || s.count!=2 || s.self<0 || !s.at_birth || steps>=4)return {};
    if(s.score_estimate(s.self)-s.score_estimate(1-s.self)>=7.)return {};
    auto map=infer(s,view.value("block_pool",json::array()));
    auto opponent=locate(s,map,s.target);
    bool sounded=std::any_of(s.own_steps.begin(),s.own_steps.end(),[](const SelfStep& step){
        return !step.hit && (step.terrain==grass || step.terrain==wet);
    });
    auto reward=[&](int p) {
        const auto& cell=map[p];
        double nearby=opponent[p];
        for(int d=0;d<4;++d)nearby+=.5*cell.pass[d]*opponent[move(p,d)];
        return (s.board[p].visits==0)*(2.+30*cell.coin+100*cell.pod)
            -(sounded?6.:1.)*cell.loud*(.7+2*nearby)-2.*s.turn_visits[p];
    };
    double best=1.1+.55*steps;
    int direction=-1;
    for(int d=0;d<4;++d) {
        int q=move(s.position,d);
        double pass=map[s.position].pass[d],future=0;
        if(pass<.55)continue;
        for(int next=0;next<4;++next)if(next!=(d^1)) {
            int r=move(q,next);
            future=std::max(future,map[q].pass[next]*reward(r)-1.5);
        }
        double value=pass*(reward(q)+.4*(1-map[q].portal)*future)-(1-pass)*3.;
        if(value>best){best=value;direction=d;}
    }
    if(direction<0)return {};
    return tactical_action(view,direction,best,"首轮捕捉保护仍有效，额外探索的预期收益高于发声和撞墙代价。");
}

// If no confirmed wall is at hand, compare the probability of finding a
// forced turn ending nearby. A short quiet approach keeps the handover cheap.
std::optional<json> approach_wall(const State& s,const json& view) {
    if(s.self!=0 || s.count!=2 || !s.score_continuous || !s.out.empty())return {};
    double lead=s.score_estimate(0)-s.score_estimate(1);
    if(lead>=(s.round==1?14.:10.))return {};
    auto map=infer(s,view.value("block_pool",json::array()));
    auto enemy=locate(s,map,s.target);
    Grid endpoint{};
    if constexpr (tactical_handover) {
        if(s.round>1 && enemy[s.position]>.86)
            return tactical_action(view,4,enemy[s.position],"猎物与当前格高度重合，在原地结束行动尝试捕捉。");
        for(int p=0;p<81;++p) {
            double approach=0.;
            for(int d=0;d<4;++d) {
                int q=move(p,d);
                approach+=map[p].pass[d]*enemy[q];
                for(int n=0;n<4;++n)if(n!=(d^1))
                    approach+=.28*map[p].pass[d]*map[q].pass[n]*enemy[move(q,n)];
            }
            endpoint[p]=1.+(s.round>1?1.6:.1)*enemy[p]-.82*std::min(1.,approach);
        }
    }
    auto option=[&](auto&& recurse,int p,int d,int depth)->double {
        int q=move(p,d);
        double pass=map[p].pass[d],pod=s.board[q].visits==0?map[q].pod:0.;
        double forced=pod+(1-pod)*map[q].stop_probability();
        double onward=0.;
        if(depth>1)for(int next=0;next<4;++next)
            onward=std::max(onward,recurse(recurse,q,next,depth-1));
        double cost=.035+.08*map[q].loud+.065*std::min(2,s.turn_visits[q])+.28*enemy[q];
        if constexpr (tactical_handover) {
            double forced_trap=(1-pod)*map[q].stop_probability();
            if(s.round>1)onward=std::max(onward,2.*enemy[q]);
            return (1-pass)*endpoint[p]+pass*(2.35*pod+forced_trap*endpoint[q]+
                   (1-forced)*.88*onward-cost+.045*(s.board[q].visits==0));
        }
        return (1-pass)+pass*(forced+(1-forced)*.88*onward-cost+.08*pod);
    };
    int best=0;
    std::array<double,4> values;
    int depth=std::clamp(12-view.value("step",0),1,3);
    for(int d=0;d<4;++d) {
        values[d]=option(option,s.position,d,depth);
        if(values[d]>values[best])best=d;
    }
    if(s.round>1 && values[best]<.56)return {};
    if constexpr (tactical_handover)
        return tactical_action(view,best,values[best],"比较每条收步路线的捕捉机会、逃生机会与对手下一回合可达范围。");
    return tactical_action(view,best,values[best],"先手的分差容易被末席反超，沿短路线寻找可强制结束回合的墙或地形。");
}

// Once a duel continues beyond the opening, an inferred exit can beat an
// otherwise safe handover. Replan after every receipt on a short simple path.
std::optional<json> duel_exit_route(const State& s,const json& view,const std::string& action) {
    if(s.count!=2 || s.round<2 || s.own_steps.size()<4 || s.exits<=s.escaped)return {};
    int depth=std::min(4,12-view.value("step",0));
    if(depth<=0)return {};
    auto map=infer(s,view.value("block_pool",json::array()));
    double peak=0.;
    for(int p=0;p<81;++p)if(s.board[p].visits==0)peak=std::max(peak,map[p].pod);
    if(peak<.18)return {};
    auto prey=locate(s,map,s.target);
    if(prey[s.position]>.50)return {};
    std::bitset<81> path;
    path.set(s.position);
    auto option=[&](auto&& recurse,int p,int d,int horizon)->double {
        int q=move(p,d);
        double pass=map[p].pass[d];
        if(path[q] || pass<.09)return 0.;
        double pod=s.board[q].visits==0?map[q].pod:0.,onward=0.;
        if(horizon>1) {
            path.set(q);
            for(int n=0;n<4;++n)onward=std::max(onward,recurse(recurse,q,n,horizon-1));
            path.reset(q);
        }
        double survive=(1-map[q].stop_probability())*(1-map[q].portal);
        return pass*(pod+(1-pod)*.95*survive*onward);
    };
    std::array<double,4> chances;
    for(int d=0;d<4;++d)chances[d]=option(option,s.position,d,depth);
    int best=int(std::max_element(chances.begin(),chances.end())-chances.begin());
    if(chances[best]<.34 || action==names[best])return {};
    return tactical_action(view,best,chances[best],"对局已经进入追逐阶段，按四步内到达逃生舱的概率选择路线。");
}

// Compare short attempts at a point-capture, including the square on which
// a collision or a trap will actually end the move.
std::optional<json> duel_capture_route(const State& s,const json& view,const std::string& action) {
    if(s.count!=2 || s.round<2 || s.target<0 || s.motions.empty())return {};
    int depth=std::min(3,12-view.value("step",0));
    if(depth<1)return {};
    auto map=infer(s,view.value("block_pool",json::array()));
    auto prey=locate(s,map,s.target);
    if(*std::max_element(prey.begin(),prey.end())<.49)return {};
    std::bitset<81> seen;
    seen.set(s.position);
    auto branch=[&](auto&& recurse,int p,int d,int horizon)->double {
        int q=move(p,d);
        if(seen[q])return 0.;
        double pass=map[p].pass[d],later=prey[q];
        if(horizon>1) {
            seen.set(q);
            for(int next=0;next<4;++next)later=std::max(later,.96*recurse(recurse,q,next,horizon-1));
            seen.reset(q);
        }
        double trap_stop=map[q].stop_probability();
        double transit=(1-trap_stop)*(1-map[q].portal);
        return (1-pass)*prey[p]+pass*(transit*later+(1-transit)*prey[q]);
    };
    std::array<double,5> chances;
    int original=4;
    for(int d=0;d<4;++d) {
        chances[d]=branch(branch,s.position,d,depth);
        if(action.starts_with(names[d]))original=d;
    }
    chances[4]=prey[s.position];
    int best=int(std::max_element(chances.begin(),chances.end())-chances.begin());
    if(chances[best]<.56 || chances[best]-chances[original]<.10)return {};
    return tactical_action(view,best,chances[best],"根据对手位置概率比较三步内的点杀路线，并计入途中撞墙或陷阱的实际收步格。");
}

// When second seat cannot end the duel now it will hand control directly to
// the hunter. Avoid disclosing a bearing if a similarly open quiet move exists.
std::optional<json> quiet_duel_step(const State& s,const json& view,const std::string& action) {
    if(s.count!=2 || s.self!=1 || s.round<2 || action.size()!=3)return {};
    int original=0;
    while(original<4 && names[original]!=action)++original;
    if(original==4)return {};
    int step=1;
    if(!s.own_steps.empty() && s.own_steps.back().round==s.round)step=s.own_steps.back().number+1;
    if(s.heartbeat && step<=19 && step%3==1)return {};
    bool sounded=std::any_of(s.own_steps.begin(),s.own_steps.end(),[](const SelfStep& x){
        return !x.hit && (x.terrain==wet || x.terrain==grass);
    });
    if(!sounded)return {};
    auto map=infer(s,view.value("block_pool",json::array()));
    auto prey=locate(s,map,s.hunter);
    int intended=move(s.position,original);
    if(map[intended].loud<.55 || map[intended].pod>.12 || prey[intended]>.20)return {};
    auto value=[&](int d) {
        int q=move(s.position,d);
        double near=prey[q];
        for(int n=0;n<4;++n)near+=.55*map[q].pass[n]*prey[move(q,n)];
        double pass=map[s.position].pass[d];
        return pass*(.16*(s.board[q].visits==0)+1.2*map[q].pod+.4*map[q].coin+
                     .32*prey[q]-map[q].loud*(.35+1.5*near)-.7*near)-
                     .4*(1-pass)-.12*std::min(2,s.turn_visits[q]);
    };
    int best=original;
    double score=value(original);
    for(int d=0;d<4;++d) {
        int q=move(s.position,d);
        if(map[q].loud>.55*map[intended].loud || map[s.position].pass[d]<std::max(.68,map[s.position].pass[original]-.14))continue;
        double candidate=value(d);
        if(candidate>score){score=candidate;best=d;}
    }
    if(best==original || score-value(original)<.18)return {};
    return tactical_action(view,best,score,"首声保护已用且下一步没有心跳掩护，改走同样通畅的安静格以减少交权后的定位风险。");
}

// A reversal can be necessary to reach another branch. Compare the fresh
// cells beyond each first step instead of forbidding the reversal itself.
bool is_retracing(const State& s,int direction) {
    if(direction<0 || direction>=4 || s.last<0)return false;
    return direction==(s.last^1) || s.turn_visits[move(s.position,direction)]>=2;
}

std::optional<json> alternate_frontier(const State& s,const Map& map,const json& view,int intended) {
    if(!is_retracing(s,intended) || s.conflicts>1)return {};
    const auto target=locate(s,map,s.target);
    const auto hunter=s.target==s.hunter?target:locate(s,map,s.hunter);
    const int depth=std::min(4,12-view.value("step",0));
    if(depth<1 || (s.round>1 && (target[s.position]>.22 || target[move(s.position,intended)]>.22)))return {};
    std::bitset<81> path;
    path.set(s.position);
    auto value=[&](auto&& self,int p,int d,int left)->double {
        const int q=move(p,d);
        const double pass=map[p].pass[d];
        if(path[q] || pass<.08)return -4.;
        const bool fresh=s.board[q].visits==0;
        double next=0.;
        path.set(q);
        if(left>1)for(int n=0;n<4;++n)next=std::max(next,self(self,q,n,left-1));
        path.reset(q);
        const double reward=fresh*(1.8+30.*map[q].coin+110.*map[q].pod);
        const double delivery=1.-std::min(1.,map[q].portal+map[q].stop_probability());
        const double exposure=map[q].loud*(.4+(s.round>1?6.:1.)*hunter[q]);
        return pass*(reward-exposure+.80*delivery*next-.4*std::min(s.turn_visits[q],3))-(1.-pass)*3.;
    };
    int best=intended;
    double incumbent=value(value,s.position,intended,depth),score=incumbent;
    for(int d=0;d<4;++d) {
        if(map[s.position].pass[d]<.64)continue;
        const double option=value(value,s.position,d,depth);
        if(option>score){score=option;best=d;}
    }
    if(best==intended || score<incumbent+1.5)return {};
    return tactical_action(view,best,score,"当前动作会折返。比较各出口后四步内可达的新格、金币和舱位，并计入途中发声与交权风险。");
}

// The opponent has already stopped. In a duel we can end the match on the
// first step that puts us ahead. Evaluate paths against that score target.
std::optional<json> last_seat_race(const State& s,const json& view,double margin,const std::string& action) {
    if(s.count!=2 || s.self!=1 || !s.at_birth || margin>=1.5)return {};
    int needed=int(std::ceil((1.5-margin)/1.8));
    int depth=std::clamp(12-view.value("step",0),1,6);
    if(needed>depth)return {};
    auto map=infer(s,view.value("block_pool",json::array()));
    auto seen=s.scores.contains(s.self)?s.scores.at(s.self).explored:std::bitset<81>{};
    auto option=[&](auto&& recurse,int p,int d,int left,int horizon)->double {
        int q=move(p,d);
        double pass=map[p].pass[d];
        if(pass<.03)return .12;
        bool fresh=!seen[q];
        double pod=s.board[q].visits==0?map[q].pod:0.;
        double trap_chance=map[q].stop_probability();
        double onward=0.;
        int remaining=left-int(fresh);
        if(remaining==0)onward=1.;
        else if(remaining<horizon) {
            seen.set(q);
            for(int next=0;next<4;++next)
                onward=std::max(onward,recurse(recurse,q,next,remaining,horizon-1));
            if(fresh)seen.reset(q);
        }
        // A wall or trap prevents all-stop settlement; a pod wins immediately.
        double advance=(1-trap_chance)*onward+trap_chance*.12;
        return (1-pass)*.12+pass*(pod+(1-pod)*(.97*advance-.025*map[q].portal)+.015*fresh*map[q].coin);
    };
    std::array<double,4> values;
    for(int d=0;d<4;++d)values[d]=option(option,s.position,d,needed,depth);
    int best=int(std::max_element(values.begin(),values.end())-values.begin());
    if(values[best]<.44 || action==names[best])return {};
    return tactical_action(view,best,values[best],"先手已经主动停止，沿成功率最高的路线补足所需的新探索格，再择时结算。");
}

// Probability mass close enough for a short reply. When two paths connect
// the same starting square to the endpoint, count the stronger path once.
#ifdef KUANSONG_REPLY_REACH
double reply_reach(const Map& map,const Grid& hunter,int endpoint) {
    Grid routes{};
    routes[endpoint]=1.;
    for(int d=0;d<4;++d) {
        const int q=move(endpoint,d);
        const double pass=map[q].pass[d^1];
        routes[q]=std::max(routes[q],.83*pass);
        for(int n=0;n<4;++n)if(n!=(d^1)) {
            const int r=move(q,n);
            const double through=1.-std::min(1.,map[q].portal+map[q].stop_probability()+map[q].pod);
            routes[r]=std::max(routes[r],.59*pass*through*map[r].pass[n^1]);
        }
    }
    return std::inner_product(routes.begin(),routes.end(),hunter.begin(),0.);
}
#endif

#ifdef KUANSONG_DISCLOSED_HANDOVER
std::optional<json> disclosed_handover(const State& s,const json& view,const std::string& action) {
    const int steps=view.value("step",0);
    if(s.count!=2 || s.self!=1 || s.round<2 || s.hunter<0 || steps>=11 ||
       s.audible_positions[1]<0 || s.conflicts>1 || !s.out.empty())return {};
    auto original=std::find(names.begin(),names.end(),action);
    if(original==names.end())return {};  // Preserve a planned sequence.
    const int incumbent=int(original-names.begin());
    auto map=infer(s,view.value("block_pool",json::array()));
    const auto hunter=locate(s,map,s.hunter);
    if(incumbent==4 && hunter[s.position]>.35)return {};
    reviewed_duel::Edges pass;
    Grid onward;
    for(int p=0;p<81;++p) {
        pass[p]=map[p].pass;
        onward[p]=(1.-map[p].stop_probability())*(1.-map[p].portal)*(1.-map[p].pod);
    }
    const auto risk=reviewed_duel::pursuit_risk(hunter,pass,onward,s.audible_positions);
    if(risk[s.position]<.065)return {};

    // Evaluate stopping and up to two more own moves. A failed edge hands
    // back the original square; an ordinary successful move keeps the option
    // to wait for its actual receipt before choosing the second direction.
    auto stop=[&](int p){return hunter[p]-risk[p];};
    const int depth=std::min(2,11-steps);
    std::bitset<81> path;
    path.set(s.position);
    auto walk=[&](auto&& self,int p,int d,int left)->double {
        const int q=move(p,d);
        const double reach=pass[p][d];
        if(path[q] || reach<.12)return stop(p)-.08;
        const bool fresh=!s.board[q].visits;
        const double pod=fresh?map[q].pod:0.;
        double next=stop(q);
        if(left>1) {
            path.set(q);
            for(int n=0;n<4;++n)next=std::max(next,.96*self(self,q,n,left-1));
            path.reset(q);
        }
        const int number=steps+depth-left+1;
        const bool masked=s.heartbeat && number<=19 && number%3==1;
        const double gain=fresh*(.012+.14*map[q].coin);
        const double disclosure=masked?0.:.09*map[q].loud;
        const double interrupted=1.-(1.-map[q].stop_probability())*(1.-map[q].portal);
        const double after=pod+(1.-pod)*(gain-disclosure+interrupted*stop(q)+(1.-interrupted)*next);
        return reach*after+(1.-reach)*stop(p);
    };
    std::array<double,5> value{};
    for(int d=0;d<4;++d)value[d]=walk(walk,s.position,d,depth);
    value[4]=stop(s.position);
    const int chosen=int(std::max_element(value.begin(),value.end())-value.begin());
    if(chosen==incumbent || chosen==4 || pass[s.position][chosen]<.70 ||
       value[chosen]<value[incumbent]+.045)return {};
    return tactical_action(view,chosen,value[chosen]-value[incumbent],
        "后席已留下可听方位，按猎手长程可达的位置比较收步和续走，选择较安全的通路并保留逃生机会。");
}
#endif

#ifdef KUANSONG_FIELD_LISTENER
Grid disclosed_reach(const State& s,const Map& map,const Grid& hunter) {
    Grid risk{};
    if(s.count<3 || s.round<2 || s.audible_positions.back()<0)return risk;
    for(int listener=0;listener<81;++listener){
        if(hunter[listener]<.003)continue;
        int alternatives=0;
        // A stationary listener knows each public displacement. Count the
        // translations of our route that give them exactly the same bearings.
        for(int dy=0;dy<9;++dy)for(int dx=0;dx<9;++dx){
            bool matches=true;
            for(int sound:s.audible_positions)if(sound>=0){
                const int shifted=9*wrap(sound/9+dy)+wrap(sound%9+dx);
                if(bearing(listener,shifted)!=bearing(listener,sound)){matches=false;break;}
            }
            alternatives+=matches;
        }
        const double identified=1./alternatives;
        Grid reach{};
        reach[listener]=1.;
        for(int step=0;step<4;++step){
            Grid next=reach;
            for(int from=0;from<81;++from)if(reach[from]>0.){
                const double continuation=from==listener?1.:
                    1.-std::min(1.,map[from].stop_probability()+map[from].portal+map[from].pod);
                for(int d=0;d<4;++d){
                    const int to=move(from,d);
                    next[to]=std::max(next[to],reach[from]*continuation*map[from].pass[d]*.85);
                }
            }
            reach=next;
        }
        for(int p=0;p<81;++p)risk[p]+=hunter[listener]*identified*reach[p];
    }
    return risk;
}
#endif

struct Search {
    const State& s;
    const Map& map;
    Grid end{},gain{},survive{},distant{},trap_endpoint{};
    std::array<bool,81> path{};
#ifdef KUANSONG_PORTAL_ROUTE
    Grid portal_finish{};
    int steps_used=0;
#endif
#ifdef KUANSONG_SOUND_BEARINGS
    Grid audible_cost{};
    int next_step=1;
#endif

    Search(const State& state,const Map& belief):s(state),map(belief){
        auto prey=locate(s,map,s.target),predator=locate(s,map,s.hunter);
#ifdef KUANSONG_FIELD_LISTENER
        const Grid listener_risk=disclosed_reach(s,map,predator);
#endif
#ifdef KUANSONG_SOUND_BEARINGS
        if(!s.own_steps.empty() && s.own_steps.back().round==s.round)next_step=s.own_steps.back().number+1;
#endif
#ifdef KUANSONG_SCORE_STAKES
        const auto stakes=score_stakes(s);
#endif
        auto coins=[&](int seat){
            auto found=s.scores.find(seat);
            return found==s.scores.end()?0:found->second.coins;
        };
        double fraction=s.exits>0?double(std::max(0,s.exits-s.escaped))/s.exits:0;
        bool hunter_next=s.hunter>=0 && s.hunter==s.neighbor(1);
        for(int p=0;p<81;++p){
            bool fresh=s.board[p].visits==0;
            double pod=fresh*map[p].pod*fraction;
            double danger=predator[p];
            for(int d=0;d<4;++d)danger+=.28*predator[move(p,d)];
            end[p]=(s.round>1?153:8)*prey[p]-(s.round>1?52:4)*danger;
            gain[p]=fresh*(4.8+36*map[p].coin)+185*pod-2.2*map[p].loud
                    -std::min(12,s.turn_visits[p]*3)-.8;
#ifdef KUANSONG_FIELD_LISTENER
            end[p]-=200.*listener_risk[p]*(1.-prey[p])*(hunter_next?1.:.75);
#ifdef KUANSONG_FIELD_TRAP
            // A hidden trap can end our turn where the listener expects us.
            gain[p]-=100.*listener_risk[p]*map[p].stop_probability()*(1.-prey[p]);
#endif
#endif
#ifdef KUANSONG_SOUND_BEARINGS
            audible_cost[p]=map[p].loud*bearing_disclosure(s,predator,p);
#endif
#ifdef KUANSONG_SCORE_STAKES
            if(s.round>1) {
                end[p]+=76.*(stakes.catch_gain-.72)*prey[p]-58.*(stakes.caught_cost-.72)*danger;
                gain[p]+=78.*(stakes.exit_gain-.70)*pod;
            }
#endif
#ifdef KUANSONG_INFORMATION_PROBE
            if(fresh && s.round<=4) {
                // Only a future decision still in this turn can exploit the clue.
                const double continuation=(1.-pod)*(1.-map[p].stop_probability());
                gain[p]+=3.2*continuation*probe_information(map[p],1.)/(1.+2.*danger);
            }
#endif
#ifdef KUANSONG_REPLY_REACH
            if(s.round>1) {
                const double reach=reply_reach(map,predator,p);
                // Successful capture in a multi-seat match relocates us.
                const double handover=reach*(1.-prey[p])*(hunter_next?1.:.65);
                end[p]-=(62.+18.*coins(s.self))*handover;
                gain[p]-=6.*map[p].loud*handover;
            }
#endif
            if constexpr (tactical_handover) {
                if(s.count==3 && s.round>1) {
                    // The third seat can move before the hunter in a reversed ring.
                    end[p]-=(hunter_next?42.:18.)*danger*(1-prey[p]);
                    end[p]+=55.*prey[p]*prey[p];
                }else if(s.count>=4 && s.round>1) {
                    end[p]+=30.*coins(s.target)*prey[p]-18.*coins(s.self)*danger;
                }
            }
            if constexpr (pursue_exit) {
                if(s.count==3)gain[p]+=55.*pod;
                else if(s.count>=4) {
                    // Later exits are worth more raw points under the referee's reward schedule.
                    gain[p]+=(30.+50.*std::min(s.escaped,2))*pod;
                    if(s.round>1)end[p]+=32.*prey[p]*prey[p];
                }
            }
            if constexpr (capture_on_handover) {
                if(s.count==3){gain[p]+=20.*pod-1.2*fresh;if(s.round>1)end[p]+=85.*prey[p]*prey[p];}
                else if(s.count>=4 && s.round>1)end[p]+=30.*coins(s.target)*prey[p]-18.*coins(s.self)*danger;
            }
            if constexpr (avoid_audible_step) {
                if(s.count==3 && s.round>1)gain[p]-=5.*map[p].loud*std::min(1.,4.*danger);
                else if(s.count>=4 && s.round>1)end[p]+=24.*coins(s.target)*prey[p]-15.*coins(s.self)*danger;
            }
            if constexpr (capture_window) {
                // Stopping converts tracked prey mass into an immediate capture.
                if(s.round>1)end[p]+=140*prey[p]*prey[p];
            }
            if constexpr (escape_routes) {
                double approaches=0., exits=0.;
                for(int d=0;d<4;++d){
                    int q=move(p,d);
                    approaches+=predator[q]*map[p].pass[d];
                    exits+=map[p].pass[d];
                }
                if(s.round>1)end[p]-=(18+55/(1+exits))*approaches;
            }
            if constexpr (frontier_value) {
                double information=0.;
                for(int d=0;d<4;++d){
                    double pass=map[p].pass[d];
                    information+=pass*(s.board[move(p,d)].visits==0)+2*pass*(1-pass);
                }
                gain[p]+=fresh*information*2.4;
            }
            if constexpr (coin_stakes) {
                // A successful capture transfers the prey's whole coin balance.
                if(s.round>1)end[p]+=30.*(coins(s.target)*prey[p]-coins(s.self)*danger);
            }
            if constexpr (pursuit_paths) {
                // A hunter can reach the endpoint via two passable edges in one turn.
                double approaching=0.;
                for(int d=0;d<4;++d){
                    int q=move(p,d);
                    for(int next=0;next<4;++next)if(next!=(d^1)){
                        approaching+=map[p].pass[d]*map[q].pass[next]*predator[move(q,next)];
                    }
                }
                if(s.round>1)end[p]-=26.*std::min(1.,approaching);
            }
#ifdef KUANSONG_PARAMETERS
            double phase=std::min(1.,s.round/12.);
            end[p]+=phase*(policy.capture*prey[p]-policy.caution*danger);
            gain[p]+=policy.pod*pod+policy.exploration*fresh;
            if constexpr (KUANSONG_TRAITS & 256) {
                // A loud square can reveal us to a nearby hunter.
                gain[p]-=(6.+policy.caution*.1)*map[p].loud*std::min(1.,4*danger);
            }
            if constexpr (KUANSONG_TRAITS & 512) {
                // The value of racing to an exit grows as seats compete for the last pods.
                int active=s.count-static_cast<int>(s.out.size());
                gain[p]+=24.*pod*std::max(0,active-std::max(0,s.exits-s.escaped));
            }
            if constexpr (KUANSONG_TRAITS & 1024) {
                double open=std::accumulate(map[p].pass.begin(),map[p].pass.end(),0.);
                end[p]-=32.*danger*std::max(0.,2.5-open);
            }
            if constexpr (KUANSONG_TRAITS & 2048) {
                gain[p]+=fresh*map[p].coin*24.*(1.-phase);
                end[p]+=40.*phase*prey[p]*prey[p];
            }
#endif
#ifdef KUANSONG_ARCHIPELAGO
            if(s.count>=3){
                if(s.round==1)gain[p]+=archipelago::initiative*fresh*(1.-map[p].loud);
                if(s.used_first_sound && s.round>1)
                    gain[p]-=4.*archipelago::bearing*map[p].loud*std::min(1.,4.*danger);
                gain[p]+=10.*archipelago::finish*pod;
                if(s.round>1)end[p]+=8.*archipelago::finish*prey[p]*prey[p];
            }
#endif
            survive[p]=(1-pod)*(1-map[p].stop_probability());
            if constexpr (trap_capture) {
                // A triggered trap ends the turn on this square; an escape ends the game for us.
                trap_endpoint[p]=(1-pod)*map[p].stop_probability()*std::max(0.,end[p]);
            }
            distant[p]=std::max(0.,end[p])+fresh*(155*pod+26*map[p].coin);
        }
        for(int depth=0;depth<8;++depth){
            Grid next=distant;
            for(int p=0;p<81;++p)for(int d=0;d<4;++d){
                int q=move(p,d);
                next[p]=std::max(next[p],.83*map[p].pass[d]*distant[q]-1.);
            }
            distant=next;
        }
#ifdef KUANSONG_PORTAL_ROUTE
        if(!s.own_steps.empty() && s.own_steps.back().round==s.round)steps_used=s.own_steps.back().number;
        for(int p=0;p<81;++p)portal_finish[p]=landing_value(map[p],p,[&](int dest) {
            return std::max(end[dest],.73*distant[dest])+24.*map[dest].coin*(s.board[dest].visits==0);
        });
#endif
    }
    double walk(int p,int d,int depth,int previous=-1,double already_sounded=-1.){
        int q=move(p,d);
#ifdef KUANSONG_MOMENTUM
        double pass=approach_pass(s,map,p,d,previous);
#else
        double pass=map[p].pass[d];
#endif
        if(pass<=.015)return -1000;
        double earned=gain[q];
#ifdef KUANSONG_SOUND_BEARINGS
        if(already_sounded<0.)already_sounded=s.used_first_sound?1.:0.;
        if(!heart_masks(s,next_step+6-depth))earned-=6.5*already_sounded*audible_cost[q];
        already_sounded+=(1.-already_sounded)*map[q].loud;
#endif
        double continuation=depth>1?end[q]:std::max(end[q],.5*distant[q]);
        path[q]=true;
        if(depth>1){
            for(int next=0;next<4;++next){
                if(!path[move(q,next)])continuation=std::max(continuation,walk(q,next,depth-1,d,already_sounded));
            }
        }
        path[q]=false;
#ifdef KUANSONG_PARAMETERS
        constexpr double discount=policy.discount;
#else
        constexpr double discount=.86;
#endif
#ifdef KUANSONG_PORTAL_ROUTE
        if(depth>=3 && steps_used+6-depth+3<=12 && map[q].portal>.001) {
            // The next two moves in a real gate are consumed by transit.
            // We may stop on the entry or continue from the paired endpoint.
            const double transit=std::max(end[q],discount*discount*portal_finish[q]);
            continuation=(1.-map[q].portal)*continuation+map[q].portal*transit;
        }
#endif
        return pass*(earned+discount*(survive[q]*continuation+(1-survive[q])*std::min(0.,end[q])+trap_endpoint[q]))
            +(1-pass)*(end[p]-5);
    }
};
json decide(const json& v,bool avoid_early_settlement=false){
    State s=read(v);
    auto pool=v.value("block_pool",json::array());
    double evidence;
    auto map=infer(s,pool,&evidence);
    // A water sound alone cannot distinguish a portal. Compare the observed
    // wet/quiet/wet sequence and later wall reports under both trajectories.
    struct Alternative {double prior;Passage passage;};
    std::vector<Alternative> alternatives;
    for(int k=0;k+2<int(s.own_steps.size());++k){
        auto a=s.own_steps[k],b=s.own_steps[k+1],c=s.own_steps[k+2];
        if(a.hit||b.hit||c.hit||a.terrain!=wet||b.terrain!=quiet||c.terrain!=wet)continue;
        const auto& tile=map[a.position];
        for(int i=0;i<25;++i){
            double prior=tile.warp[i]/std::max(.01,tile.terrain[wet]);
            if(prior>.022)alternatives.push_back({prior,{k,i}});
        }
    }
    std::stable_sort(alternatives.begin(),alternatives.end(),[](const auto& a,const auto& b){return a.prior>b.prior;});
    double best=evidence+3;
    for(size_t i=0;i<std::min<size_t>(3,alternatives.size());++i){
        auto& alternative=alternatives[i];
        auto tested=read(v,alternative.passage);
        double fit;
        auto corrected=infer(tested,pool,&fit);
        fit+=std::log(alternative.prior);
        if(fit>best){best=fit;s=std::move(tested);map=std::move(corrected);}
    }
    Search search(s,map);
    auto here=s.position;
    search.path[here]=true;
    std::array<double,5> scores{};
    for(int d=0;d<4;++d)scores[d]=search.walk(here,d,6,s.last);
    scores[4]=search.end[here]-1.5;
    // A wall also ends the turn and can yield a fresh wall report.
    if(*std::max_element(scores.begin(),scores.begin()+4)<=-999)scores[4]+=2;
    if(avoid_early_settlement && search.end[here]<55.)scores[4]-=2000.;
    int selected=v.value("step",0)>=28?4:int(std::max_element(scores.begin(),scores.end())-scores.begin());
#ifdef KUANSONG_FIELD_SPARRING
    if(v.value("step",0)<28 && s.count==2){
        // Directional preferences estimated on Nov 24-25. These are only an
        // ingredient of the sparring opponent, alongside visible tactics.
        const int n=v.value("step",0);
        const auto prior=field_turns::direction_weights(s.last,n);
        const auto prey=locate(s,map,s.target);
        if(s.round>1 && prey[here]>.62)selected=4;
        else {
            std::array<double,5> weights{};
            const double best=*std::max_element(scores.begin(),scores.end());
            for(int d=0;d<5;++d){
                double legal=d==4?1.:map[here].pass[d];
                weights[d]=prior[d]*(.05+.95*legal)*std::exp(std::clamp((scores[d]-best)/35.,-4.,0.));
            }
            uint32_t salt=2166136261u;
            for(char c:pool.dump())salt=(salt^static_cast<unsigned char>(c))*16777619u;
            for(const auto& m:s.motions)salt=(salt^uint32_t(1+m.direction+4*m.hit))*16777619u;
            for(const auto& m:s.own_steps)salt=(salt^uint32_t(1+m.direction+4*m.hit))*16777619u;
            salt^=uint32_t(n+36*s.round+1307*s.self);
            salt^=salt>>16;salt*=0x7feb352du;salt^=salt>>15;salt*=0x846ca68bu;salt^=salt>>16;
            double draw=(double(salt)+.5)/4294967296.*std::accumulate(weights.begin(),weights.end(),0.);
            for(int d=0;d<5;++d)if((draw-=weights[d])<=0.){selected=d;break;}
        }
    }
#endif
#ifdef KUANSONG_FUTURE_STOPS
    if(!avoid_early_settlement)if(auto choice=future_stops(s,map,v,selected))return *choice;
#endif
#ifdef KUANSONG_EXPECTED_PAYOUT
    if(!avoid_early_settlement)if(auto choice=payout_choice(s,map,v,selected))return *choice;
#endif
    if constexpr (table_margin) {
        if(s.count>2 && !avoid_early_settlement) {
            if(auto lead=s.settlement_margin();lead && *lead>=4.)selected=4;
        }
    }
#ifdef KUANSONG_SETTLEMENT_STEP
    if(s.count>2 && !avoid_early_settlement && v.value("step",0)<12) {
        if(auto lead=s.settlement_margin();lead && *lead>=-1.8 && *lead<2.) {
            // A fresh square can separate us from the table mean at settlement.
            const auto prey=locate(s,map,s.target);
            if(search.end[here]<55.) {
                double best=.72;
                for(int d=0;d<4;++d) {
                    const int q=move(here,d);
                    if(s.board[q].visits)continue;
                    const double reach=map[here].pass[d]*(1.-map[q].portal)*(1.-map[q].stop_probability());
                    const double value=reach*(1.+.4*map[q].coin+.8*prey[q]);
                    if(value>best){selected=d;best=value;}
                }
            }
        }
    }
#endif
    if constexpr (compare_frontiers) {
        if(!avoid_early_settlement)
            if(auto route=alternate_frontier(s,map,v,selected))return *route;
    }
    if constexpr (mask_portal_exit) {
        if(!avoid_early_settlement)
            if(auto timed=portal_timing(s,v,names[selected]))return *timed;
    }
    json candidates=json::array();
    for(int d=0;d<5;++d)candidates.push_back({{"action",names[d]},{"score",scores[d]}});
    const auto target=s.target<0?std::string("未知"):std::to_string(s.target)+"号";
    return {{"version",1},{"event_id",v.at("event_id")},{"action",names[selected]},
        {"trace",{{"candidates",candidates},{"rejected",json::array()},{"evidence",{v.at("event_id")}},
         {"expected","当前猎物为"+target+(selected==4?"，结束行动并核对捕捉结果。":
             "，向"+names[selected]+"推进并根据墙壁和声响更新判断。")}}}};
}
}

#ifdef KUANSONG_ARENA
nlohmann::json arena_decision(const nlohmann::json& view){return decide(view);}
#ifdef KUANSONG_WALL_DEPARTURE
std::optional<json> reconsider_opening_wall(const json& view,const json& incumbent) {
    if(view.value("step",0)!=0 || view.value("round",0)<2 || !view.contains("walls") || !view.at("walls").is_string())return {};
    const auto action=incumbent.at("action").get<std::string>();
    auto it=std::find(names.begin(),names.begin()+4,action);
    if(it==names.begin()+4)return {};
    const int dir=int(it-names.begin());
    const auto walls=view.at("walls").get<std::string>();
    if(walls.size()!=12 || walls.compare(3*dir,3,"墙")!=0)return {};
    const auto reason=incumbent.at("trace").at("expected").get<std::string>();
    if(reason.find("所有相容状态")!=reason.npos || reason.find("点杀")!=reason.npos)return {};
    const auto s=read(view);
    if(s.count!=2 || s.self<0 || s.target<0 || s.own_steps.empty())return {};
    const auto& last=s.own_steps.back();
    bool just_hit=last.hit && last.position==s.position && last.round==s.round-1;
#ifdef KUANSONG_EARLY_DEPARTURE
    if(!just_hit && reason.find("探")==reason.npos)return {};
#else
    if(!just_hit || last.number!=1)return {};
#endif
    const auto map=infer(s,view.value("block_pool",json::array()));
    const auto rival=locate(s,map,s.target);
    if(rival[s.position]>.20)return {};
    auto gain=[&](int p) {
        const double fresh=!s.board[p].visits;
        return fresh*(1.+12.*map[p].coin+31.*map[p].pod)+5.*rival[p]-.7*map[p].loud;
    };
    int chosen=-1;
    double best=.15;
    for(int d=0;d<4;++d) {
        if(walls.compare(3*d,3,"空")!=0 || map[s.position].pass[d]<.55)continue;
        const int q=move(s.position,d);
        double onward=0.;
        for(int n=0;n<4;++n)if(n!=(d^1))
            onward=std::max(onward,map[q].pass[n]*gain(move(q,n)));
        const double reach=map[s.position].pass[d];
        const double score=reach*(gain(q)+.65*(1.-map[q].stop_probability())*onward)-(1.-reach)*2.;
        if(score>best){best=score;chosen=d;}
    }
    if(chosen<0)return {};
    return tactical_action(view,chosen,best,"本回合起步时已知前方有墙，比较相邻通路及再走一步的探索、逃生与捕捉机会。");
}
#endif
std::optional<nlohmann::json> settlement_choice(const nlohmann::json& view,const std::string& action,
                                                const std::string& reason,double sample_equity,int settlement_step){
#ifdef KUANSONG_OBSERVED_STOPS
    if(reason.find("所有相容状态")!=reason.npos)return {};
#endif
    auto state=read(view);
    if constexpr (mask_portal_exit) {
        if(reason.find("所有相容状态")==reason.npos)
            if(auto timed=portal_timing(state,view,action))return timed;
    }
    if constexpr (duel_intercept) {
        if(state.round>1 && action!="停止" && state.target>=0 && view.value("step",0)>0){
            double evidence;
            auto map=infer(state,view.value("block_pool",json::array()),&evidence);
            double mass=locate(state,map,state.target)[state.position];
#ifdef KUANSONG_PARAMETERS
            constexpr double threshold=policy.intercept;
#else
            constexpr double threshold=.87;
#endif
            if(mass>threshold)return json{{"version",1},{"event_id",view.at("event_id")},{"action","停止"},
                {"trace",{{"candidates",json::array({{{"action","停止"},{"score",mass}}})},
                {"evidence",{view.at("event_id")}},{"rejected",json::array()},
                {"expected","行动与声响记录共同指向猎物当前同格，停止以捕捉。"}}}};
        }
    }
    auto margin=state.settlement_margin();
#ifdef KUANSONG_OBSERVED_STOPS
    // A moving pair of stops has continued in live play. Until a match has
    // revealed that behaviour, keep a supported map-sample estimate, but
    // never promote an unverified exploration-count estimate to a win.
    if(state.count==2 && state.self==1 && state.last>=0 &&
       state.stop_history.first_walked_and_stopped() && sample_equity<0.)margin.reset();
#endif
#ifdef KUANSONG_DISCLOSED_HANDOVER
    if(!margin && reason.find("所有相容状态")==reason.npos)
        if(auto choice=disclosed_handover(state,view,action))return choice;
#endif
#ifdef KUANSONG_FRONTIER_RACE
    if(!margin && state.count==2 && view.value("step",0)<11 &&
       reason.find("所有相容状态")==reason.npos && reason.find("点杀")==reason.npos &&
       reason.find("重合")==reason.npos){
        bool race=state.round==1 && state.self==0;
#ifdef KUANSONG_TEMPO_RACE
        race=state.round==1 || state.last_rival_steps>=4;
#endif
        if(race){
            // Use the reachable unexplored frontier and the current pod map.
            // Replan after each receipt; round-one capture protection applies
            // to both seats and does not protect them from a rival escaping.
            auto frontier=decide(view);
            if(frontier.at("action")!=action){
                frontier["trace"]["expected"]=state.round==1?
                    "首轮按可通行路线比较新格、金币和逃生舱机会，收到地形回执后再选择方向。":
                    "对手上一回合进行了长距离移动，按当前可达的猎物和逃生舱重新比较走法。";
                return frontier;
            }
        }
    }
#endif
#ifdef KUANSONG_FUTURE_STOPS
    if(!margin && (action=="停止" || action.size()==3) && reason.find("所有相容状态")==reason.npos &&
       reason.find("点杀")==reason.npos && state.self>=0 && state.self<state.count-1) {
        const int chosen=int(std::find(names.begin(),names.end(),action)-names.begin());
        if(chosen==4 || (chosen<4 && state.board[state.position].wall_report[chosen]==0)) {
            auto map=infer(state,view.value("block_pool",json::array()));
            if(auto choice=future_stops(state,map,view,chosen))return choice;
        }
    }
#endif
#ifdef KUANSONG_PORTAL_ROUTE
    if(!margin && state.round>1 && state.self>=0 && view.value("step",0)<=8 && action.size()==3 &&
       reason.find("所有相容状态")==reason.npos && reason.find("点杀")==reason.npos && reason.find("捕捉")==reason.npos) {
        const int planned=int(std::find(names.begin(),names.end(),action)-names.begin());
        if(planned<4) {
            auto map=infer(state,view.value("block_pool",json::array()));
            const auto prey=locate(state,map,state.target);
            const int p=state.position;
            auto payoff=[&](int cell) {
                double worth=prey[cell]+1.2*map[cell].pod*(state.board[cell].visits==0);
                for(int n=0;n<4;++n) {
                    const int next=move(cell,n);
                    worth=std::max(worth,.78*map[cell].pass[n]*(prey[next]+1.2*map[next].pod*(state.board[next].visits==0)));
                }
                return worth;
            };
            auto option=[&](int d) {
                const int q=move(p,d);
                const double portal=map[q].portal;
                return map[p].pass[d]*((1.-portal)*payoff(q)+.84*portal*landing_value(map[q],q,payoff));
            };
            int best=planned;
            double score=option(planned);
            for(int d=0;d<4;++d) {
                const int q=move(p,d);
                if(map[q].portal<.16 || map[p].pass[d]<.65)continue;
                const double alternative=option(d);
                if(alternative>score){score=alternative;best=d;}
            }
            if(best!=planned && score>option(planned)+.085 && score>.18)
                return tactical_action(view,best,score,"将普通水格和传送门分别估值，计入两步中转后各个配对出口附近的点杀与逃生机会。");
        }
    }
#endif
#ifdef KUANSONG_SOUND_BEARINGS
    if(!margin && state.used_first_sound && state.round>1 && action.size()==3 &&
       !heart_masks(state,view.value("step",0)+1) && reason.find("所有相容状态")==reason.npos &&
       reason.find("同格")==reason.npos && reason.find("点杀")==reason.npos && reason.find("捕捉")==reason.npos) {
        const int intended=int(std::find(names.begin(),names.end(),action)-names.begin());
        if(intended<4) {
            auto map=infer(state,view.value("block_pool",json::array()));
            auto hunter=locate(state,map,state.hunter);
            const int p=state.position,intended_cell=move(p,intended);
            auto cost=[&](int d) {
                const int q=move(p,d);
                const double pass=approach_pass(state,map,p,d,state.last);
                return pass*(map[q].loud*bearing_disclosure(state,hunter,q)
                      -.30*(state.board[q].visits==0)-1.8*map[q].pod-.6*map[q].coin)
                      +1.4*(1.-pass)+.15*std::min(2,state.turn_visits[q]);
            };
            if(map[intended_cell].loud>.46 && map[intended_cell].pod<.12 && hunter[intended_cell]<.20) {
                int best=intended;
                double lowest=cost(intended);
                for(int d=0;d<4;++d) {
                    if(approach_pass(state,map,p,d,state.last)<.68)continue;
                    const double option=cost(d);
                    if(option<lowest){best=d;lowest=option;}
                }
                if(best!=intended && cost(intended)-lowest>.40)return tactical_action(view,best,cost(intended)-lowest,
                    "首声保护已用，比较不同走法可能向猎手泄露的新方位，兼顾沿途得分和通行率。");
            }
        }
    }
#endif
#ifdef KUANSONG_SCORE_STAKES
    if(!margin && state.round>1 && state.score_continuous && state.target>=0 &&
       reason.find("所有相容状态")==reason.npos && !(action=="停止" && reason.find("同格")!=reason.npos)) {
        const auto stakes=score_stakes(state);
        auto capture=duel_capture_route(state,view,action);
        auto escape=duel_exit_route(state,view,action);
        auto worth=[](const std::optional<json>& route,double stake){
            return route?stake*route->at("trace").at("candidates")[0].at("score").get<double>():0.;
        };
        const double hunt_value=worth(capture,stakes.catch_gain),pod_value=worth(escape,stakes.exit_gain);
        if(capture && hunt_value>.32 && hunt_value>=pod_value)return capture;
        if(escape && pod_value>.27)return escape;
    }
#endif
#ifdef KUANSONG_EXPECTED_PAYOUT
    if(margin && reason.find("所有相容状态")==reason.npos && reason.find("点杀")==reason.npos) {
        const int planned=int(std::find(names.begin(),names.end(),action)-names.begin());
        auto map=infer(state,view.value("block_pool",json::array()));
        if(auto choice=payout_choice(state,map,view,planned))return choice;
    }
#endif
#ifdef KUANSONG_MOMENTUM
    if(!margin && state.last>=0 && action.size()==3 && reason.find("所有相容状态")==reason.npos &&
       reason.find("点杀")==reason.npos && reason.find("捕捉")==reason.npos) {
        const int planned=int(std::find(names.begin(),names.end(),action)-names.begin());
        if(planned<4 && planned!=state.last) {
            auto map=infer(state,view.value("block_pool",json::array()));
            const int p=state.position,straight=state.last,q=move(p,straight);
            const double walk=approach_pass(state,map,p,straight,-1),dash=approach_pass(state,map,p,straight,straight);
            if(dash-walk>.29 && dash>.72 && !state.turn_visits[q]) {
                auto hunter=locate(state,map,state.hunter);
                auto reward=[&](int d) {
                    const int dest=move(p,d);
                    return approach_pass(state,map,p,d,state.last)*(.7+.7*(state.board[dest].visits==0)
                        +5.*map[dest].pod+2.*map[dest].coin-.3*map[dest].loud-.9*hunter[dest]);
                };
                if(reward(straight)>reward(planned)+.17)return tactical_action(view,straight,dash,
                    "当前已有同向助跑，利用直行穿越疑似树篱，通路与下一格收益优于转弯。");
            }
        }
    }
#endif
#ifdef KUANSONG_INFORMATION_PROBE
    if(!margin && state.round<=4 && view.value("step",0)<6 && action.size()==3 &&
       reason.find("所有相容状态")==reason.npos && reason.find("点杀")==reason.npos && reason.find("捕捉")==reason.npos) {
        const int original=int(std::find(names.begin(),names.end(),action)-names.begin());
        if(original<4) {
            auto map=infer(state,view.value("block_pool",json::array()));
            auto prey=locate(state,map,state.target);
            const int intended=move(state.position,original);
            if(prey[intended]<.18 && map[intended].pod<.13) {
                auto estimate=[&](int d) {
                    const int q=move(state.position,d);
                    const double pass=map[state.position].pass[d];
                    const double information=state.board[q].visits?0.:probe_information(map[q],pass);
                    return information*(1.-map[q].stop_probability())+.45*pass*(state.board[q].visits==0)
                          +pass*(3.*map[q].pod+1.5*map[q].coin)-1.75*(1.-pass)-.35*map[q].loud;
                };
                int best=original;
                double score=estimate(original);
                for(int d=0;d<4;++d) {
                    if(map[state.position].pass[d]<.7 || state.board[move(state.position,d)].visits)continue;
                    const double other=estimate(d);
                    if(other>score){best=d;score=other;}
                }
                if(best!=original && score>estimate(original)+.45)return tactical_action(view,best,score,
                    "前段选择可通行且回执区分度更高的新格，根据下一条墙壁或地形线索继续规划。");
            }
        }
    }
#endif
#ifdef KUANSONG_REPLY_REACH
    if(!margin && state.count==2 && state.round>1 && state.hunter>=0 && action=="停止" &&
       reason.find("所有相容状态")==reason.npos && reason.find("同格")==reason.npos && reason.find("点杀")==reason.npos) {
        auto map=infer(state,view.value("block_pool",json::array()));
        auto hunter=locate(state,map,state.hunter);
        const double current=reply_reach(map,hunter,state.position);
        if(current>.31 && hunter[state.position]<.16) {
            int chosen=-1;
            double best=current-.12;
            for(int d=0;d<4;++d) {
                const int q=move(state.position,d);
                const double pass=map[state.position].pass[d];
                if(pass<.66 || state.turn_visits[q]>1)continue;
                const double danger=pass*(reply_reach(map,hunter,q)-hunter[q]+.10*map[q].loud)
                                    +(1.-pass)*current;
                if(danger<best){best=danger;chosen=d;}
            }
            if(chosen>=0)return tactical_action(view,chosen,current-best,
                "按已知通路检查对方两步可达范围，先走到较难被追上的格子，再决定交权。");
        }
    }
#endif
    if constexpr (compare_frontiers) {
        if(!margin && action.size()==3 && reason.find("所有相容状态")==reason.npos &&
           reason.find("点杀")==reason.npos && reason.find("捕捉")==reason.npos) {
            const int d=int(std::find(names.begin(),names.end(),action)-names.begin());
            if(is_retracing(state,d)) {
                auto map=infer(state,view.value("block_pool",json::array()));
                if(auto route=alternate_frontier(state,map,view,d))return route;
            }
        }
    }
#ifdef KUANSONG_SAMPLED_SETTLEMENT
    if(margin && sample_equity>=0. && reason.find("所有相容状态")==reason.npos) {
#ifdef KUANSONG_SETTLEMENT_STEP
        if(settlement_step>=0)return tactical_action(view,settlement_step,sample_equity,
            "先手已停止，按相容地图比较立即结算和再走一格后结算，下一步有望提高胜率。");
#endif
        if(sample_equity>=.78)
            return tactical_action(view,4,sample_equity,"先手已主动停止。按相容地图逐格重算双方探索分和静默金币，立即结算占优。");
        if(sample_equity<=.32 && action=="停止" && reason.find("点杀")==reason.npos &&
           reason.find("同格")==reason.npos) {
            if(auto race=last_seat_race(state,view,std::min(0.,*margin),action))return race;
            return decide(view,true);
        }
        // The sampled scores already incorporate overlap, portal transit and coins.
        return {};
    }
#endif
#ifdef KUANSONG_TRAP_PHASE
    if(action=="停止" && state.self>=0 && state.count==2 && state.score_continuous &&
       reason.find("所有相容状态")==reason.npos && reason.find("点杀")==reason.npos &&
       (state.self==0 || (margin && *margin<0.)) && state.score_estimate(state.self)-state.score_estimate(1-state.self)<4.) {
        bool candidate=false;
        for(int d=0;d<4;++d) {
            const auto& q=state.board[move(state.position,d)];
            candidate|=q.terrain==grass || q.confirmed_trap;
        }
        if(candidate) {
            auto map=infer(state,view.value("block_pool",json::array()));
            auto hunter=locate(state,map,state.hunter);
            int chosen=-1;
            double best=.53;
            for(int d=0;d<4;++d) {
                const int q=move(state.position,d);
                const double forced=map[state.position].pass[d]*map[q].stop_probability();
                const double value=forced*(1.+.55*hunter[q])-.12*map[q].loud;
                if(value>best){best=value;chosen=d;}
            }
            if(chosen>=0)return tactical_action(view,chosen,best,"根据树丛和陷阱前次的回执选择交权格，利用预计会触发的陷阱保留下一回合。");
        }
    }
#endif
    if constexpr (capture_on_handover || spawn_tracking) {
        if((!margin || *margin<1.5) && reason.find("所有相容状态")==reason.npos)
            if(auto capture=duel_capture_route(state,view,action))return capture;
    }
    if constexpr (pursue_exit) {
        if(!margin && reason.find("所有相容状态")==reason.npos &&
           !(action=="停止" && (reason.find("同格")!=reason.npos || reason.find("点杀")!=reason.npos)))
            if(auto route=duel_exit_route(state,view,action))return route;
    }
    if constexpr (avoid_audible_step) {
        if(!margin && reason.find("所有相容状态")==reason.npos && reason.find("点杀")==reason.npos)
            if(auto quiet=quiet_duel_step(state,view,action))return quiet;
    }
    if constexpr (score_by_overlap) {
        if(margin && state.count==2 && reason.find("所有相容状态")==reason.npos) {
            if(auto equity=settlement_equity(state,view.value("block_pool",json::array()))) {
                if(*equity>.25 && action!="停止")
                    return tactical_action(view,4,*equity,"对齐双方首次探索顺序并计入未公示金币后，立即结算更有利。");
                if(*equity<.08 && action=="停止" && reason.find("同格")==reason.npos &&
                   reason.find("点杀")==reason.npos && reason.find("捕捉")==reason.npos) {
                    if(auto stop=wall_stop(state,view))return stop;
                    return decide(view,true);
                }
                return {};
            }
        }
    }
    if constexpr (protected_scout) {
        if(action=="停止" && (!margin || *margin<1.5))
            if(auto extension=opening_extension(state,view))return extension;
    }
    if constexpr (guard_duel_settlement) {
#ifdef KUANSONG_HANDOVER_207
        if(state.count==2 && state.moved_this_round && action=="停止"){
            const auto& here=state.board[state.position];
            int unknown_edges=0;
            for(int d=0;d<4;++d)unknown_edges+=here.edge[d]<0 && here.wall_report[d]<0;
            if(!state.conflicts && unknown_edges>=archipelago::wall_information){
                for(int d=0;d<4;++d){
                    if(d==state.last || here.edge[d]==1)continue;
                    if(here.edge[d]==0 || here.wall_report[d]==0)
                        return tactical_action(view,d,unknown_edges,
                            "本轮已经移动，原地交权仍会继续游戏。利用已知阻挡检查捕捉，并取得私信墙况。");
                }
            }
            // The frozen seat proposed a stop. Searching for a different wall
            // to prevent all-stop settlement no longer offers that benefit.
            return {};
        }
#endif
        if constexpr (selective_wall_stop) {
            if(auto selected=selective_handover(state,view,action,reason))return selected;
        }
        if constexpr (race_to_settle) {
            if(margin && reason.find("所有相容状态")==reason.npos && reason.find("同格")==reason.npos &&
               !(action=="停止" && (reason.find("点杀")!=reason.npos || reason.find("捕捉")!=reason.npos)))
                if(auto race=last_seat_race(state,view,*margin,action))return race;
        }
        if(action=="停止" && reason.find("所有相容状态")==reason.npos) {
            if constexpr (tactical_handover) {
                if(auto route=approach_wall(state,view))return route;
            }
            if constexpr (!selective_wall_stop) {
                if(auto stop=wall_stop(state,view))return stop;
            }
            if constexpr (seek_wall_handover && !tactical_handover) {
                if(state.round==1 || (reason.find("点杀")==reason.npos && reason.find("捕捉")==reason.npos &&
                   reason.find("同格")==reason.npos))
                    if(auto route=approach_wall(state,view))return route;
            }
        }
    }
    if constexpr (follow_short_intercept) {
        if(reason.find("所有相容状态")==reason.npos && (!margin || *margin<1.5))
            if(auto intercept=short_intercept(state,view,action))return intercept;
    }
    if(!margin || view.value("step",0)>=22)return {};
    if(*margin>=(table_margin?1.5:3.5) && action!="停止"){
        return json{{"version",1},{"event_id",view.at("event_id")},{"action","停止"},
            {"trace",{{"candidates",json::array({{{"action","停止"},{"score",*margin}}})},
            {"rejected",json::array()},{"evidence",{view.at("event_id")}},
            {"expected","其余座位已主动停止，按已公开的探索和金币估算领先，停止以触发结算。"}}}};
    }
    if(*margin<1 && action=="停止" && reason.find("同格")==reason.npos && reason.find("捕捉")==reason.npos){
        return decide(view,true);
    }
    return {};
}
#else
int main(){
    try{
        for(std::string line;std::getline(std::cin,line);)
            std::cout<<decide(json::parse(line)).dump()<<std::endl;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
#endif
