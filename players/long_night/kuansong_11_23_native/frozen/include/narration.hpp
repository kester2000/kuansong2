#pragma once
#include "opening.hpp"
namespace night {
inline int roundedShare(double x){return clamp(int(lround(x*20))*5,0,100);}
inline void addRef(vector<int>& refs,int seq){
    if(seq>=0 && find(refs.begin(),refs.end(),seq)==refs.end())refs.push_back(seq);
}
inline json narrate(const Record& rec,const Ensemble& ensemble,const Planner& pl,
                    const Ambush& policy,Decision decision){
    json facts=json::array(),guesses=json::array();
    vector<int> refs;
    addRef(refs,rec.poolSeq);
    if(rec.wallSeq>=0){
        facts.push_back({{"text","最近一次墙壁提示描述的是当时所在格，上下左右依次为"+wallString(rec.lastWall)+"。"},{"evidence_seq",{rec.wallSeq}}});
        addRef(refs,rec.wallSeq);
    }
    if(rec.soundSeq>=0){
        facts.push_back({{"text",rec.sound==4?string("最近一次声源私信提示发声者与我当时同格。"):"最近一次收到声源方向时，声源位于我当时的"+bearings[rec.sound]+"方。"},{"evidence_seq",{rec.soundSeq}}});
        addRef(refs,rec.soundSeq);
    }
    bool found[2]{};
    for(auto it=rec.events.rbegin();it!=rec.events.rend();++it){
        const auto& e=*it;
        if(e.kind!=MOVE||found[e.actor])continue;
        found[e.actor]=true;addRef(refs,e.seq);
        if(e.actor){
            string report="对手最近一次公开尝试向"+labels[e.arg]+"移动，";
            if(e.tone<0)report+="该步碰壁。";
            else if(e.tone==WET)report+="该步发出啪嗒声。";
            else if(e.tone==GRASS)report+="该步传出树丛声。";
            else if(e.tone==TRAP)report+="该步触发陷阱。";
            else report+="该步移动成功。";
            facts.push_back({{"text",report},{"evidence_seq",{e.seq}}});
        }
        if(found[0]&&found[1])break;
    }
    if(!rec.events.empty())addRef(refs,rec.events.back().seq);
    double phase=0;for(auto& s:policy.duel.base.belief.boards)if(s.w.phase[0])phase+=s.weight;
    double ceiling=ensemble.valid?min(.99,.67+.004*ensemble.valid):.45;
    if(!ensemble.samples.empty()){
        guesses.push_back({{"text","用公开区块图对照已收墙形和脚步，当前可能位于区块 "+string(pl.pool.block[decision.topBlock]->id)+"。"},
                           {"confidence",min(ceiling,decision.blockChance)},{"evidence_seq",refs}});
        if(decision.chance>.12 && rec.round>1){
            int r=signed9(decision.bestRel/9),c=signed9(decision.bestRel%9);
            guesses.push_back({{"text","目标相对我的推测位置为行差 "+to_string(r)+"、列差 "+to_string(c)+"（下、右为正）。"},
                               {"confidence",min(ceiling,decision.chance)},{"evidence_seq",refs}});
        }
        if(phase>.55)guesses.push_back({{"text","地形反馈与门的配对关系提示，我可能尚在亚空间。"},
                                         {"confidence",min(ceiling,phase)},{"evidence_seq",refs}});
    }
    string reason=decision.reason;
    int d=decision.action;
    if(d<4 && ensemble.valid){
        int open=roundedShare(1-policy.blocked[d]);
        string option="向"+labels[d];
        if(reason.find("试探这条边")!=string::npos)
            reason=option+"探边。约 "+to_string(100-open)+"% 的候选会碰壁，新的四面提示可以区分这些候选。";
        else if(phase>.85)
            reason=option+"移动。啪嗒声与后续脚步支持尚在亚空间的推测，先走向配对出口。";
        else if(rec.round==1)
            reason=option+"试走。按开局墙形和已走路线，约 "+to_string(open)+"% 的候选允许这一方向，争取探索分并控制发声。";
        else if(decision.chance>.48 && policy.duel.base.finish.value[d]>.24)
            reason=option+"接近候选终点。双方公开脚步把目标集中到较少位置，抵达重合候选后可停止点杀。";
        else if(policy.duel.base.finish.value[d]>.26)
            reason=option+"试走。按地形与公开步数，剩余 "+to_string(11-rec.requests)+" 步内有路线可能抵达逃生舱或完成点杀。";
        else
            reason=option+"探索。结合历史墙形和公开轨迹，约 "+to_string(open)+"% 的候选允许该步，继续寻找得分位置。";
    }
    if(d==4 && rec.round>1 && pl.enemy[0]>.5 && rec.requests<11)
        reason="公开脚步与地形线索对应的候选中，约 "+to_string(roundedShare(pl.enemy[0]))+"% 显示目标同格，停步尝试点杀。";
    return {{"reason",reason},{"knowledge",{{"facts",facts},{"hypotheses",guesses}}}};
}
} // namespace night
