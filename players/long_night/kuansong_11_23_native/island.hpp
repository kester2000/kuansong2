#pragma once

extern const int islandWater, islandExplore, islandPursuit;
extern const int islandCommit;

// All weights use the seat's surviving layouts. Coordinates never come from a replay.
static void islandDecision(const Planner& pl, json& result, int budget, const array<double,5>& finish) {
    const auto& r=pl.rec;
    if(!r.fromStart || r.recovery || pl.scale<=0 || r.requests>=budget) return;
    const auto original=result.at("action").get<string>();
    auto found=find(labels.begin(),labels.end(),original);
    if(found==labels.end()) return;
    int prior=int(found-labels.begin());
    array<double,4> utility{}, wetRepeat{}, directWin{}, open{};
#ifdef KUANSONG_ACOUSTIC
    array<double,4> knownLoud{}, nextFresh{};
#endif
    double overlap=0,transit=0;
    for(const auto& sample:pl.worlds.samples) {
        const auto& w=pl.worlds.states[sample.state];
        const double weight=sample.weight*pl.scale;
        const int p=w.pos[0], enemy=w.pos[1], phase=w.phase[0];
        overlap+=weight*(p==enemy);
        transit+=weight*(phase!=0);
        for(int d=0;d<4;++d) {
            int q=step(p,d);
            if(phase) q=phase==2?p:place(slot(p),pl.pool.tile(sample.layout.id[slot(p)],p).portal);
            else if(!Pool::pass(pl.pool.wallType(w,sample.layout.id[slot(p)],sample.layout.id[slot(q)],p,d),r.dash==d)) {
                double win=(r.round>1 && p==enemy);
                directWin[d]+=weight*win;
                utility[d]+=weight*(6*win-1.4);
                continue;
            }
            const auto& tile=pl.pool.tile(sample.layout.id[slot(q)],q);
            const int bit=1<<loc(q);
            const bool visited=w.seen[0][slot(q)]&bit;
            const bool loud=phase!=2 && (tile.ground==2 || tile.ground==3 || tile.ground==7);
            const bool exit=tile.ground==4;
            const bool coin=tile.item==1 && !((w.seen[0][slot(q)]|w.seen[1][slot(q)])&bit);
            open[d]+=weight;
            wetRepeat[d]+=weight*(visited && loud);
#ifdef KUANSONG_ACOUSTIC
            knownLoud[d]+=weight*loud;
            // A dry retreat can still lead to an unvisited square on the next move.
            // Stop this short lookahead at tiles that can change the local topology.
            bool frontier=!visited;
            if(!frontier && phase==0 && tile.ground==0 && tile.item==0) {
                for(int j=0;j<4;++j) {
                    int dest=step(q,j);
                    if(!Pool::pass(pl.pool.wallType(w,sample.layout.id[slot(q)],sample.layout.id[slot(dest)],q,j),j==d))continue;
                    const auto& further=pl.pool.tile(sample.layout.id[slot(dest)],dest);
                    if(further.ground==0 && !(w.seen[0][slot(dest)]&(1<<loc(dest))))frontier=true;
                }
            }
            nextFresh[d]+=weight*frontier;
#endif
            directWin[d]+=weight*exit;
            double value=6*exit+1.8*coin+(.45+.22*islandExplore)*(!visited)-.25*visited;
            value-=islandWater*(visited && loud ? .9 : .12*loud);
            value+=(.25+.5*islandPursuit)*(r.round>1 && q==enemy);
            utility[d]+=weight*value;
        }
    }
    if(r.round>1 && overlap>.30) return;
#ifdef KUANSONG_ACOUSTIC
    if(prior<4 && knownLoud[prior]>.88 && directWin[prior]<.12 && transit<.1) {
#ifdef KUANSONG_PRIOR_AUDIT
        const auto& calculation=result.at("calculation");
        if(calculation.contains("prior_reversal")){
            auto [loud,quiet]=calculation.at("prior_reversal").get<array<int,2>>();
            if(prior==loud && quiet<4 && open[quiet]>.88 && knownLoud[quiet]<.12){
                result["action"]=labels[quiet];
                result["reason"]="基础动作加分翻转了交权排序，选择扣去加分后领先的安静方向。";
                return;
            }
        }
#else
        int dry=-1;
        for(int d=0;d<4;++d) {
            if(open[d]<.88 || knownLoud[d]>.12)continue;
            if(!(islandCommit&16) && nextFresh[d]<.35)continue;
            if(finish[prior]>finish[d]+.18)continue;
            if(dry<0 || utility[d]+nextFresh[d]>utility[dry]+nextFresh[dry])dry=d;
        }
        if(dry>=0){
            result["action"]=labels[dry];
            result["reason"]="所选方向很可能暴露声响，改走已核实可通的安静方向。";
            return;
        }
#endif
    }
#endif
    if(islandCommit && r.round>1 && r.requests>=7) {
        // In a portal phase any directional input advances the same transit.
        // The discounted terminal estimate may fluctuate across one intermediate receipt.
        const double floor=(islandCommit&4)?.18:.28;
        if((islandCommit&1) && prior==4 && transit>.95 && finish[0]>floor) {
            result["action"]=labels[0];
            result["reason"]="相容局面确认处于传送过程，完成下一段传送后再判断是否收步。";
            return;
        }
        if((islandCommit&2) && prior<4 && wetRepeat[prior]>.85 && finish[prior]>.20) {
            int dry=-1;
            for(int d=0;d<4;++d)
                if(open[d]>.8 && wetRepeat[d]<.15 && finish[d]>=finish[prior]*((islandCommit&4)?.72:.86)
                   && (dry<0 || finish[d]>finish[dry])) dry=d;
            if(dry>=0) {
                result["action"]=labels[dry];
                result["reason"]="另一条路线的终局估值接近，优先避开重复有声格。";
                return;
            }
        }
    }
    const int best=int(max_element(utility.begin(),utility.end())-utility.begin());
    if(prior==4) {
        if(!islandExplore || r.round<=1 || r.requests<11 || open[best]<.8) return;
        if(transit<.6 && utility[best]<(.82-.17*islandExplore)) return;
        result["reason"]="超过基础探索视野，依据当前传送阶段、可走性和新格收益再走一步。";
    } else {
        const bool avoid=islandWater && wetRepeat[prior]>.63 && wetRepeat[best]+.25<wetRepeat[prior];
        const bool hunt=islandPursuit && directWin[best]>.28 && directWin[best]>directWin[prior]+.2;
        if(!(avoid || hunt) || utility[best]<utility[prior]+.35 || best==prior) return;
        result["reason"]=hunt?"相容地图上这一方向有更高的立即终局机会。":"先前到过的有声格会重复暴露位置，改走更有收益的方向。";
    }
    result["action"]=labels[best];
}
