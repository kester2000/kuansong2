#pragma once

// Describes the very same sampled boards used by the decision search.
// The caller has already restricted the record to this seat's visible prefix.
inline void describeChoice(json& trace,const Record& record,const Ensemble& ensemble,
                           const Ambush& policy,const Scout& scout,int action) {
    const auto& boards=policy.duel.base.belief.boards;
    trace["method"]=json::array();
    const bool contest=std::any_of(policy.duel.objective.begin(),policy.duel.objective.end(),[](double v){return v!=0;});
    const bool searched=scout.choices[4]>0;
    if(contest)trace["method"].push_back("交权综合值计入交权搜索、当轮终局机会和上一层的首选动作。");
    if(searched)trace["method"].push_back("首轮探索的停止列是继续试走需要超过的门槛。");
    if(searched || contest){
        const auto& scores=searched?scout.choices:policy.duel.objective;
        int other=action==0?1:0;
        for(int d=0;d<5;++d)if(d!=action && scores[d]>scores[other])other=d;
        trace["comparison"]={{"criterion",searched?"首轮探索估值":"交权综合估值"},
            {"selected",labels[action]},{"other",labels[other]},
            {"selectedValue",scores[action]},{"otherValue",scores[other]}};
    }
    if(!ensemble.valid || boards.empty())return;
    array<double,5> wall{},escape{},catchAtEnd{},audible{},handover{},newTile{};
    double sum=0,squared=0;
    for(const auto& s:boards){
        double wt=s.weight;sum+=wt;squared+=wt*wt;
        const bool heart=record.heart==1 || (record.heart<0 &&
            find(s.board.ground.begin(),s.board.ground.end(),9)!=s.board.ground.end());
        for(int d=0;d<5;++d){
            int next=d==4?-1:s.go[s.start][d];
            const bool blocked=d!=4 && next<0;
            int p=next<0?s.origin:s.position(next);
            bool exits=next>=0 && s.board.ground[p]==4;
            int tone=next<0||exits?QUIET:s.observed(next,s.start);
            bool sounded=tone==GRASS || tone==WET || tone==BERRY;
            if(blocked)wall[d]+=wt;
            if(exits)escape[d]+=wt;
            if(!exits && record.round>1 && p==s.enemyPos)catchAtEnd[d]+=wt;
            if(sounded && s.w.revealed.everSound && (!heart || record.requests%3!=0))audible[d]+=wt;
            if(!exits && (d==4 || blocked || tone==TRAP))handover[d]+=wt;
            if(next>=0 && !s.w.phase[0] && !(s.w.scored[0][slot(p)]&(1<<loc(p))))newTile[d]+=wt;
        }
    }
    if(sum<=0 || squared<=0)return;
    auto shares=[&](const char* name,const array<double,5>& weights,bool appliesToStop){
        json values=json::array();
        for(int d=0;d<5;++d){
            if(d==4 && !appliesToStop)values.push_back(nullptr);
            else values.push_back(clamp(weights[d]/sum,0.,1.));
        }
        return json{{"name",name},{"values",move(values)}};
    };
    trace["forecast"]={{"effectiveSamples",sum*sum/squared},{"recovery",record.recovery},
        {"rows",json::array({shares("本步撞墙",wall,false),shares("本步逃生",escape,false),
            shares("在落点收步可点杀",catchAtEnd,true),shares("公屏提示对手留意声响",audible,false),
            shares("停止、撞墙或陷阱结束此次行动",handover,true),shares("本步首次探索此格",newTile,false)})}};
}
