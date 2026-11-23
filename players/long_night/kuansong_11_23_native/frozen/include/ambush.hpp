#pragma once
#include "contest.hpp"
namespace night {
struct Ambush {
    DuelPolicy duel;
    Decision duelChoice;
    double gainBits[4]{},blocked[4]{},noisy[4]{},crowd=0,exitThreat=0;
    explicit Ambush(const Planner& pl):duel(pl){}
    Decision choose(){
        Decision res=duelChoice=duel.choose();auto& base=duel.base;auto& pl=base.pl;auto& r=pl.rec;
        if(base.belief.boards.empty()||r.requests>=11)return res;
        double hints[4][16]{};
        double fresh=0;
        for(auto& s:base.belief.boards){
            auto& w=s.w;double wt=s.weight;
            crowd+=wt*w.revealed.riskEstimate(s.origin,s.enemyPos);
            fresh+=wt*w.revealed.everSound;
            for(int p=0;p<81;++p)if(s.board.ground[p]==4){
                if(s.enemyDistance[p]<=5 && w.seen[1][slot(p)])exitThreat+=wt;
                break;
            }
            int hint=0;for(int j=0;j<4;++j)if(w.phase[0]||Pool::pass(s.board.edge[s.origin][j],true))hint|=1<<j;
            for(int d=0;d<4;++d){
                int v=s.go[s.start][d];
                if(v<0){blocked[d]+=wt;hints[d][hint]+=wt;continue;}
                int tone=s.observed(v,s.start);
                if(tone==WET||tone==GRASS||tone==BERRY)noisy[d]+=wt;
            }
        }
        for(int d=0;d<4;++d)for(double n:hints[d])if(n>0)gainBits[d]-=n*log2(n/blocked[d]);
        int enemySteps=0,lastSteps=0,enemyTurns=0;
        bool enemyStopped=false;
        for(auto& e:r.events){
            if(e.actor && e.kind==MOVE && e.tone>=0)++enemySteps;
            if(e.actor && e.kind==ENDTURN){lastSteps=enemySteps;enemyStopped=e.arg==1;enemySteps=0;++enemyTurns;}
        }
        bool idle=enemyTurns && lastSteps==0 && enemyStopped;
        bool quiet=enemyStopped && lastSteps<=3;
        bool conceal=false;
        if(r.round==1 && r.pid==0){
            if(r.requests==0 && base.attack<.25)conceal=true;
            if(r.requests>=1 && fresh>.72 && base.attack<.30)conceal=true;
            if(r.requests>=2 && base.attack<.25)conceal=true;
        }else if(r.round==1 && r.pid==1 && idle && r.requests>=1 && base.attack<.28){
            conceal=true;
        }else if(r.round==1 && r.pid==1 && !idle && base.attack<.34){
            conceal=true;
        }else if(r.round>1 && r.fromStart){
            if(idle && base.leadChance>.94 && ((r.pid==1&&!r.requests) || base.attack<.49))conceal=true;
            if(quiet && base.leadChance>.90 && base.attack<.32 && exitThreat<.32)conceal=true;
            if(lastSteps>=4 && base.leadChance>.75 && crowd<.25 && base.attack<.16 && exitThreat<.20)conceal=true;
            if(base.leadChance>.9 && r.requests>=2 && base.attack<.15 && crowd<.47 && exitThreat<.22)conceal=true;
        }
        if(conceal){
            res.action=4;
            res.reason=r.round==1?"首轮保护仍在，收短公开轨迹，保留位置线索。":"双方的公开轨迹支持我方得分领先；当前当轮制胜机会有限，暂时收步。";
        }
        // A likely collision after already moving earns a private four-side hint.
        // Avoid it when a voluntary stop could immediately settle a won game.
        if(res.action==4 && r.requests>0 && pl.enemy[0]<.08){
            int probe=-1;double best=.14;
            for(int d=0;d<4;++d){
                double utility=gainBits[d]-.58*(1-blocked[d])-.8*noisy[d];
                if(blocked[d]>.54&&utility>best){best=utility;probe=d;}
            }
            if(probe>=0){
                res.action=probe;res.reason="候选中该侧多有阻挡，其余三面仍不确定；试探这条边，若碰壁便可取得新的私有墙形。";
            }
        }
        return res;
    }
};
} // namespace night
