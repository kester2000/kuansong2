#define night frozen_entry
#include "frozen/include/narration.hpp"
#undef night
#include "numbered-sounds.hpp"
#include <iostream>
#include <sstream>

using namespace frozen_entry;
#include "action-trace.hpp"
#ifndef ASTRA_RELEASE_NAME
#define ASTRA_RELEASE_NAME "隔壁正式赛 Astra"
#endif

json frozenDecision(const json& input) {
    Record record(input);
    sound_receipts::apply(record,input,MOVE,GRASS,WET,BERRY,MASKED);
    Pool pool(record.ids);
    Ensemble ensemble(pool,record);
    Planner planner(pool,record,ensemble);
    Ambush policy(planner);
    Decision decision=policy.choose();
    auto beforeScout=decision;
    Scout scout(policy);
    if(record.round==1) decision=scout.adjust(decision);

    auto response=narrate(record,ensemble,planner,policy,decision);
    auto memory=record.save();
    const auto& forecast=policy.duel.base;
    memory["plan"]={forecast.lead,forecast.leadChance,forecast.attack,forecast.goalDir};
    memory["fit"]={ensemble.states.size(),ensemble.valid,ensemble.attempts};
    const auto& legal=input.at("legal_actions");
    string action=labels[decision.action];
    if(!legal.empty() && find(legal.begin(),legal.end(),action)==legal.end())action=legal.front();
    const bool forcedStop=legal.size()==1 && legal.front()=="停止";
    response["action"]=action;
    response["memory"]=move(memory);
    json stages=json::array();
#ifdef ASTRA_TRACE_LAYERS
    auto stage=[&](const char* name,const Decision& d){
        stages.push_back({{"name",name},{"action",labels[d.action]},{"reason",d.reason}});
    };
    stage("当轮终局与基础行动",policy.duel.controllerChoice);
    if(policy.duel.compared)stage("交权搜索与停止门槛",policy.duelChoice);
    stage("隐蔽与探墙规则",beforeScout);
#else
    stages.push_back({{"name","交权搜索、隐蔽与探墙规则"},{"action",labels[beforeScout.action]},{"reason",beforeScout.reason}});
#endif
    if(record.round==1)stages.push_back({{"name","首轮探索规则"},{"action",labels[decision.action]},{"reason",decision.reason}});
    if(forcedStop){
        response["reason"]="裁判已确认本席本回合的 12 步移动，第 13 次请求只能停止。";
        stages.push_back({{"name","本步合法动作"},{"action",action},{"reason",response["reason"]}});
    }
    json rows=json::array();
#ifdef ASTRA_TRACE_LAYERS
    if(policy.duel.compared)rows.push_back({{"name","交权搜索值"},{"values",policy.duel.continuation}});
#endif
    if(!forecast.belief.boards.empty() && record.requests<11)
        rows.push_back({{"name","终局搜索值"},{"values",forecast.finish.value}});
    if(any_of(policy.duel.objective.begin(),policy.duel.objective.end(),[](double x){return x!=0;}))
        rows.push_back({{"name","交权搜索叠加终局机会与原动作偏好"},{"values",policy.duel.objective}});
    if(scout.choices[4]>0)rows.push_back({{"name","首轮探索估值（停止列为门槛）"},{"values",scout.choices}});
    response["calculation"]={{"strategy",ASTRA_RELEASE_NAME},{"stages",stages},{"rows",rows}};
    if(!forcedStop)describeChoice(response["calculation"],record,ensemble,policy,scout,decision.action);
#ifdef ASTRA_TRACE_LAYERS
    if(policy.duel.compared){
        response["calculation"]["composition"]={{"finishWeight",DuelPolicy::finishWeight},{"priorWeight",DuelPolicy::priorWeight},
            {"prior",labels[policy.duel.controllerChoice.action]}};
        std::ostringstream formula;
        formula<<"交权综合值 = 交权搜索值 + "<<DuelPolicy::finishWeight<<" × 终局搜索值。基础层首选「"
               <<labels[policy.duel.controllerChoice.action]<<"」再加 "<<DuelPolicy::priorWeight<<"。";
        response["calculation"]["method"][0]=formula.str();
    }
#endif
    if(!forcedStop && !rows.empty()){
        for(auto e=record.events.rbegin();e!=record.events.rend();++e){
            if(e->kind==ROUND || e->kind==ENDTURN)break;
            if(e->kind!=MOVE || e->actor!=0)continue;
            if(e->tone==WET){
                const auto& criterion=rows.back();
                const auto scores=criterion.at("values").get<array<double,5>>();
                const int bestMove=int(max_element(scores.begin(),scores.begin()+4)-scores.begin());
                auto& stop=response["stopComparison"];
                stop={{"rows",rows},{"criterion",criterion.at("name")},{"bestMove",labels[bestMove]},
                      {"moveValue",scores[bestMove]},{"stopValue",scores[4]},{"evidence_seq",{e->seq}}};
                if(scout.choices[4]>0 && any_of(policy.duel.objective.begin(),policy.duel.objective.end(),[](double x){return x!=0;})){
                    stop["label"]="冠军的交权综合估值";stop["scores"]=policy.duel.objective;stop["scoutScores"]=scout.choices;
                }
            }
            break;
        }
    }
    return response;
}
