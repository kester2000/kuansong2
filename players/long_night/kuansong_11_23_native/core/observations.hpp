#pragma once
#include "model.hpp"
#include <nlohmann/json.hpp>
namespace night {
using json=nlohmann::json;
inline const array<string,5> labels={"上","下","左","右","停止"};
inline const array<string,9> bearings={"左上","正上","右上","正左","同格","正右","左下","正下","右下"};
inline string textOf(const json& e) {
    string t;
    for(auto& f:e.at("fragments"))if(f.value("type","")=="text")t+=f.value("text","");
    return t;
}
inline bool has(const string& s,const string& part){return s.find(part)!=string::npos;}
inline int numberAfter(const string& s,const string& mark,int otherwise=0){
    auto p=s.find(mark);
    return p==string::npos?otherwise:atoi(s.c_str()+p+mark.size());
}
inline int wallHint(const string& t){
    string mark="上下左右 顺序分别是：";auto i=t.rfind(mark);if(i==string::npos)return -1;
    i=t.find_first_not_of(" \r\n",i+mark.size());if(i==string::npos)return -1;
    if(t.size()-i<12)return -1;
    int mask=0;
    for(int d=0;d<4;d++,i+=3){
        if(t.compare(i,3,"空")==0)mask|=1<<d;
        else if(t.compare(i,3,"墙")!=0)return -1;
    }
    return mask;
}
inline string wallString(int mask){
    string s;for(int d=0;d<4;++d)s+=mask&(1<<d)?"空":"墙";return s;
}
inline void from_json(const json& j,Event& e){
    e={j[0],j[1],j[2],j[3],j[4],j[5],j[6],j.size()>7?int(j[7]):0};
}
inline void to_json(json& j,const Event& e){
    j=json::array({e.kind,e.actor,e.arg,e.tone,e.bearing,e.dash,e.seq});if(e.flags)j.push_back(e.flags);
}
struct Record {
    string proposals;
    vector<string> ids;
    vector<Event> events;
    int poolSeq=-1,lastWall=-1,wallSeq=-1,sound=-1,soundSeq=-1,round=1,requests=0,dash=-1;
    int openingWall=-1,openingWallSeq=-1,randomResetSeq=-1;
    bool fromStart=true,ignoreTotals=false;
    int turn=0,pid=0,heart=-1,recovery=0;
    explicit Record(const json& ob){
        auto& m=ob.at("memory");pid=ob.at("player_id");turn=ob.at("turn_id");round=ob.at("round");
        if(m.is_object()){
            poolSeq=m.value("poolSeq",-1);proposals=m.value("proposals",string());ids=m.value("pool",ids);events=m.value("events",events);
            openingWall=m.value("openingWall",-1);openingWallSeq=m.value("openingWallSeq",-1);
            randomResetSeq=m.value("randomResetSeq",-1);
            lastWall=m.value("wall",-1);wallSeq=m.value("ws",-1);sound=m.value("sound",-1);
            soundSeq=m.value("ss",-1);heart=m.value("heart",-1);fromStart=m.value("start",true);
            recovery=m.value("recovery",0);ignoreTotals=m.value("ignoreTotals",false);
        }
        requests=m.value("turn",-1)==turn?m.value("requests",0):0;
        vector<json> messages;
        for(auto& e:ob.at("public_messages"))messages.push_back(e);
        for(auto& e:ob.at("private_messages"))if(e.value("recipient",-1)==pid)messages.push_back(e);
        sort(messages.begin(),messages.end(),[](auto& a,auto& b){return int(a["seq"])<int(b["seq"]);});
        int actor=0,prev=m.value("dash",-1),heard=-1,secret=-1,doors=0,coins[2]{};
        for(auto& e:messages){
            string t=textOf(e);int seq=e.at("seq");
            if(e.at("channel")=="private"){
                int w=wallHint(t);
                if(w>=0){
                    if(openingWall<0 && has(t,"【开局】")){openingWall=w;openingWallSeq=seq;}
                    lastWall=w;wallSeq=seq;events.push_back({WALL,0,w,0,-1,-1,seq});
                }
                int parsed=-1;for(int i=0;i<9;++i)if(has(t,"来自【"+bearings[i]+"方】"))parsed=i;
                if(has(t,"同一片液体里")||has(t,"进入了你所在的树丛")||has(t,"进入了你的小树丛")||has(t,"暗中你低估")||has(t,"两个人，狭小的隔间"))parsed=4;
                if(parsed>=0){heard=parsed;sound=parsed;soundSeq=seq;}
                if(has(t,"移动进入【树丛】"))secret=GRASS;
                if(has(t,"移动发出【啪嗒声】"))secret=WET;
                if(has(t,"【浆果丛】"))secret=BERRY;
                continue;
            }
            if(ids.empty())for(auto& f:e["fragments"])if(f.value("type","")=="markdown"){
                string md=f.value("text","");string key="<font color=red>";size_t p=0;
                while((p=md.find(key,p))!=string::npos){
                    p+=key.size();auto end=md.find("</font>",p);if(end==string::npos)break;
                    string id=md.substr(p,end-p);if(id.starts_with("EXIT "))id="E"+id.substr(5);
                    if(any_of(begin(diagrams),std::end(diagrams),[&](auto& b){return b.id==id;})&&find(ids.begin(),ids.end(),id)==ids.end()){ids.push_back(id);poolSeq=seq;}
                    p=end+7;
                }
            }
            if(has(t,"首轮玩家保护")||has(t,"被随机传送至地图其他地方")){
                events.clear();proposals.clear();fromStart=false;ignoreTotals=true;prev=-1;lastWall=-1;sound=-1;wallSeq=soundSeq=-1;
                randomResetSeq=seq;
                continue;
            }
            if(has(t,"金币公示")){
                int who=-1;
                for(auto& f:e["fragments"]){
                    if(f.value("type","")=="mention")who=(int(f["player_id"])!=pid);
                    if(who>=0&&has(f.value("text",""),"获得了 "))coins[who]=numberAfter(f["text"],"获得了 ");
                }
            }
            if(has(t,"门曾被按钮触发") && has(t,"共发生 ")){
                doors=numberAfter(t,"共发生 ",-1);
                if(doors>=0 && !ignoreTotals)events.push_back({BUTTON_TOTAL,0,doors,-1,-1,-1,seq});
            }
            if(has(t,"主阶段 >> 第 ")&&numberAfter(t,"主阶段 >> 第 ")>1){
                events.push_back({ROUND,0,ignoreTotals?-1:doors,ignoreTotals?-1:coins[0],ignoreTotals?-1:coins[1],-1,seq});ignoreTotals=false;
                doors=coins[0]=coins[1]=0;
            }
            if(has(t,"在公屏选择方向")){
                for(auto& f:e["fragments"])if(f.value("type","")=="mention")actor=(int(f["player_id"])!=pid);
                prev=-1;
            }
            if(has(t,"本回合的完整行动轨迹")){
                auto last=find_if(events.rbegin(),events.rend(),[](const Event& e){return e.kind==CAPTURE || e.kind==ENDTURN || e.kind==ROUND;});
                bool captured=last!=events.rend() && last->kind==CAPTURE;
                if(!captured && has(t,"(捕捉)")){
                    events.push_back({CAPTURE,actor,0,0,-1,-1,seq});
                    captured=true;
                }
                const int ending=captured?2:has(t,"(停止)")?1:0;
                events.push_back({ENDTURN,actor,ending,0,-1,-1,seq});
            }
            if(has(t,"[第 "))for(int d=0;d<4;++d)if(has(t,"向 "+labels[d]+" 移动")){
                bool blocked=has(t,"碰撞【墙壁】"),beat=has(t,"巨大的心跳");
                int tone=(beat && actor)?MASKED:QUIET;
                if(beat)heart=1;
                else if(!blocked&&numberAfter(t,"[第 ")%3==1)heart=0;
                if(has(t,"移动发出【啪嗒声】"))tone=WET;
                if(has(t,"移动进入【树丛】"))tone=GRASS;
                if(secret>=0&&!actor)tone=secret;
                if(has(t,"移动触发【陷阱】"))tone=TRAP;
                if(has(t,"已抵达【逃生舱】"))tone=ESCAPED;
                events.push_back({MOVE,actor,d,blocked?-1:tone,actor?heard:beat?-3:has(t,"请其他玩家留意私信声响信息")?-2:-1,prev,seq});
                events.back().flags=(has(t,"本局首次发声")?1:0)|(has(t,"请其他玩家留意私信声响信息")?2:0)|(beat?4:0);
                prev=blocked?-1:d;heard=secret=-1;break;
            }
            if(has(t,"被捕捉！"))events.push_back({CAPTURE,actor,0,0,-1,-1,seq});
        }
        dash=prev;
        if(ids.empty())ids={"45","46","47","48","49","50","51","5","2","6","13","14","4","8","9","10","11","12","23","24","E15","E16","E1","E4","E5","E6","E7","E8"};
    }
    json save()const{
        return {{"events",events},{"openingWall",openingWall},{"openingWallSeq",openingWallSeq},{"randomResetSeq",randomResetSeq},{"proposals",proposals},{"pool",ids},{"poolSeq",poolSeq},{"turn",turn},{"requests",requests+1},{"wall",lastWall},
                {"ws",wallSeq},{"sound",sound},{"ss",soundSeq},{"dash",dash},{"start",fromStart},{"ignoreTotals",ignoreTotals},{"heart",heart},{"recovery",recovery}};
    }
};
} // namespace night
