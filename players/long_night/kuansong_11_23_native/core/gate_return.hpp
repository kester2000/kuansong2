#pragma once

namespace night {

// The last two own moves were away from a wet square. Require the sampled
// boards to agree that reversing the last step will re-enter its two-way gate.
inline int returnDirection(const Record& record) {
    int reverse = -1;
    for (auto it = record.events.rbegin(); it != record.events.rend(); ++it) {
        if (it->kind == ENDTURN || it->kind == ROUND) break;
        if (it->kind != MOVE || it->actor) continue;
        if (it->tone < 0) return -1;
        if (reverse >= 0) return it->tone == WET ? reverse : -1;
        reverse = it->arg ^ 1;
    }
    return -1;
}

inline void considerGateReturn(const Planner& planner, int remaining, json& result, json& calculation) {
    const auto& record = planner.rec;
    const auto& worlds = planner.worlds;
    if (record.round < 2 || remaining < 4 || worlds.valid < 24 ||
        !record.fromStart || record.recovery) return;
    const int gate = returnDirection(record);
    const auto chosen = find(labels.begin(), labels.begin()+4, result.at("action").get<string>());
    if (gate < 0 || chosen == labels.begin()+4 || gate == chosen-labels.begin()) return;
    const int parent = int(chosen-labels.begin());

    double totalSquared = 0;
    for (const auto& sample : worlds.samples) {
        const auto& state = worlds.states[sample.state];
        const int q = step(state.pos[0],gate);
        if (state.phase[0] || !(state.seen[0][slot(q)] & (1<<loc(q))) ||
            planner.pool.tile(sample.layout.id[slot(q)],q).ground != 3) return;
        double w = sample.weight*planner.scale;
        totalSquared += w*w;
    }
    if (totalSquared > 1./16.) return;

    BeliefSearch belief(planner);
    array<vector<RouteState>,2> halves;
    array<double,2> mass{}, squared{}, loss{};
    for (int i = 0; i < int(belief.boards.size()); ++i) {
        const auto& s = belief.boards[i];
        const int to = s.go[s.start][gate];
        if (to < 0 || s.nodes[to%s.baseCount].phase != 2) return;
        const int q = s.position(to);
        if (s.board.ground[s.board.exitTo[q]] != 3 ||
            (s.board.item[q] >= 3 && s.board.item[q] <= 5)) return;
        const int h = outcomeHalf(worlds.samples[i],s.w);
        halves[h].push_back({i,s.start});
        mass[h] += s.weight;
        squared[h] += s.weight*s.weight;

        // Price an immediate empty collision in this layout only. The rival
        // must be able to reach the exposed square within our distance search.
        const int p = s.origin, distance = s.enemyDistance[p];
        if (s.go[s.start][parent] < 0 && p != s.enemyPos && distance <= 11)
            loss[h] += s.weight * s.w.revealed.riskEstimate(p,s.enemyPos)
                        * pow(EndSearch::stepDiscount,distance);
    }
    const double fullLoss = loss[0]+loss[1];
    if (fullLoss <= 0) return;
    for (int h = 0; h < 2; ++h)
        if (mass[h] <= 0 || mass[h]*mass[h] < 8.*squared[h]) return;

    EndSearch finish(belief);
    finish.horizon = min(11,remaining);
    finish.run();
    const auto full = finish.value;
    if (full[gate] <= 0 || full[gate] <= full[parent] - fullLoss) return;
    for (int h = 0; h < 2; ++h) {
        finish.value.fill(0);
        finish.search(halves[h],finish.horizon,0);
        if (finish.value[gate] <= 0 || finish.value[gate] <= finish.value[parent]-loss[h])
            return;
    }
    const string reason = "回走一步可重新进入已走过的双向门。计入原方向空撞交权后对手追到本格的风险，整组和两组样本都支持返门续走。";
    result["action"] = labels[gate];
    result["reason"] = reason;
    calculation["stages"].push_back({{"name","返门与空撞交权比较"},{"action",labels[gate]},
        {"reason",reason},{"gate_value",full[gate]},{"parent_value",full[parent]},
        {"collision_cost",fullLoss}});
}

} // namespace night
