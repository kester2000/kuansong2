#pragma once
#include <charconv>
#include <map>
#include <string_view>
#include <tuple>

// QQ may deliver a numbered private bearing on either side of the public move.
// Bind by round, emitting seat and step while both records are still identifiable.
// Keep original evidence indices, including across incremental memory checkpoints.
namespace sound_receipts {
using nlohmann::json;
using Key=std::tuple<int,int,int>;

inline bool prefix(std::string_view& text,std::string_view token){
    if(!text.starts_with(token))return false;
    text.remove_prefix(token.size());return true;
}
inline bool integer(std::string_view& text,int& value){
    const auto [end,error]=std::from_chars(text.data(),text.data()+text.size(),value);
    if(error!=std::errc{})return false;
    text.remove_prefix(static_cast<size_t>(end-text.data()));return true;
}
inline int direction(const std::string& text){
    static const std::array<std::string,9> names={"左上","正上","右上","正左","同格","正右","左下","正下","右下"};
    for(int d=0;d<9;++d)if(text.find("来自【"+names[d]+"方】")!=std::string::npos)return d;
    for(const char* clue:{"同一片液体里","进入了你所在的树丛","进入了你的小树丛","暗中你低估","两个人，狭小的隔间"})
        if(text.find(clue)!=std::string::npos)return 4;
    return -1;
}
template<class Text,class Number> void index(json& input,Text textOf,Number numberAfter){
    std::map<int,std::pair<int,int>> turns;
    std::map<Key,int> moves,beats;
    int round=1,actor=-1;
    for(const auto& m:input.at("public_messages")){
        const auto text=textOf(m);
        const int seq=m.at("seq");
        if(text.find("主阶段 >> 第 ")!=std::string::npos){
            round=numberAfter(text,"主阶段 >> 第 ",0);actor=-1;turns[seq]={round,actor};
        }
        if(text.find("在公屏选择方向")!=std::string::npos){
            actor=-1;
            for(const auto& f:m.at("fragments"))if(f.value("type","")=="mention")actor=f.at("player_id");
            turns[seq]={round,actor};
        }
        if(actor<0 || text.find("[第 ")==std::string::npos || text.find(" 移动")==std::string::npos)continue;
        const Key key={round,actor,numberAfter(text,"[第 ",0)};
        if(text.find("请其他玩家留意私信声响信息")!=std::string::npos && !moves.emplace(key,seq).second)moves[key]=-1;
        if(text.find("巨大的心跳")!=std::string::npos && !beats.emplace(key,seq).second)beats[key]=-1;
    }
    auto& messages=input.at("private_messages");
    json retained=json::array(),sounds=json::array(),terrain=json::array();
    for(auto& m:messages){
        int emitter=-1,step=0;
        const auto text=textOf(m);
        const int bearing=direction(text);
        std::string_view stamp(text);
        if(prefix(stamp,"[第 ") && integer(stamp,step) && prefix(stamp," 步]") &&
           text.find("声响被巨大的心跳声掩盖")!=std::string::npos){
            const int self=input.at("player_id"),seq=m.at("seq");
            auto boundary=turns.upper_bound(seq);
            if(m.value("recipient",-1)==self && boundary!=turns.begin()){
                const auto [stampedRound,active]=std::prev(boundary)->second;
                auto found=beats.find({stampedRound,self,step});
                const bool wet=text.find("移动发出【啪嗒声】")!=std::string::npos;
                const bool grass=text.find("移动进入【树丛】")!=std::string::npos;
                if((wet||grass) && found!=beats.end() && found->second>=0 && (active==self || found->second<seq))
                    terrain.push_back({{"source",seq},{"move",found->second},{"terrain",int(wet)},{"round",stampedRound},{"step",step}});
            }
            continue;
        }
        stamp=text;
        if(!prefix(stamp,"[") || !integer(stamp,emitter) || !prefix(stamp,"号(第") ||
           !integer(stamp,step) || !prefix(stamp,"步)]") || bearing<0){
            retained.push_back(std::move(m));continue;
        }
        if(m.value("recipient",-1)!=input.at("player_id") || step<1 || emitter!=(int(input.at("player_id"))^1))continue;
        const int seq=m.at("seq");
        auto boundary=turns.upper_bound(seq);
        if(boundary==turns.begin())continue;
        const auto [stampedRound,active]=std::prev(boundary)->second;
        auto found=moves.find({stampedRound,emitter,step});
        // After this seat has handed over, a delayed receipt can still match its
        // earlier public step. Never attach to a future turn of another seat.
        if(found!=moves.end() && found->second>=0 && (active==emitter || found->second<seq))
            sounds.push_back({{"source",seq},{"move",found->second},{"bearing",bearing},{"round",stampedRound},{"step",step}});
    }
    messages=std::move(retained);
    input["numbered_sounds"]=std::move(sounds);
    input["numbered_terrain"]=std::move(terrain);
}

template<class Visit> void grouped(const json& input,const char* list,const char* field,Visit visit){
    if(!input.contains(list))return;
    std::map<int,json> byMove;
    for(const auto& cue:input.at(list)){
        auto [it,first]=byMove.emplace(int(cue.at("move")),cue);
        auto& entry=it->second;
        if(first)entry["evidence_seq"]=json::array({cue.at("move")});
        entry["evidence_seq"].push_back(cue.at("source"));
        if(cue.at("source")>entry.at("source"))entry["source"]=cue.at("source");
        if(entry.at(field)!=cue.at(field))entry[field]=-1;
    }
    for(auto& [_,cue]:byMove)visit(cue);
}

template<class Record> void apply(Record& record,const json& input,int moveKind,int grass,int wet,int berry,int masked){
    // The judge's public heartbeat is identical over silent and sounding ground.
    // Until the matching private terrain notice arrives, both remain possible.
    for(auto& e:record.events)if(e.kind==moveKind && e.actor==0 && (e.flags&4) && e.tone==0)e.tone=masked;
    grouped(input,"numbered_sounds","bearing",[&](const json& cue){
        for(auto& e:record.events){
            if(e.kind!=moveKind || e.actor!=1 || e.tone<0 || e.seq!=cue.at("move"))continue;
            e.bearing=cue.at("bearing");
            if(e.bearing<0){
                for(const auto& seq:cue.at("evidence_seq"))if(record.soundSeq==seq){record.sound=-1;record.soundSeq=-1;}
            }else if(cue.at("source")>=record.soundSeq){
                record.sound=e.bearing;record.soundSeq=cue.at("source");
            }
        }
    });
    grouped(input,"numbered_terrain","terrain",[&](const json& cue){
        const int observed=cue.at("terrain");
        const int tone=observed<0?masked:observed?wet:grass;
        for(auto& e:record.events){
            if(e.kind!=moveKind || e.actor!=0 || e.seq!=cue.at("move") || e.tone<0)continue;
            // A separate private berry notice refines the generic masked grass sound.
            if(e.tone!=berry || tone!=grass)e.tone=tone;
        }
    });
}
}
