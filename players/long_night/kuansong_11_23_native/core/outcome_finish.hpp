#pragma once
#ifdef KUANSONG_OUTCOME_CONSENSUS
#include "outcome_consensus.hpp"
#endif

namespace night {

// A blocked step can end the turn on the target. A wet step can mean either
// ordinary water or the first of three portal commands. In both cases compare
// the conditional continuations before committing to a root direction.
inline void earlyOutcomeFinish(const Planner& planner, int remaining, json& result, json& calculation) {
    const auto& record = planner.rec;
    const auto& worlds = planner.worlds;
    if (record.round < 2 || record.requests >= 7 || remaining < 3 ||
        !record.fromStart || record.recovery || worlds.valid < 24) return;

    const string incumbent = result.at("action");
    const auto original = find(labels.begin(), labels.end(), incumbent);
    if (original == labels.end() || (record.requests == 0 && incumbent == "停止")) return;

    array<double,4> wallCapture{}, pass{}, water{}, gate{};
    double squared = 0;
    for (const auto& sample : worlds.samples) {
        const State& state = worlds.states[sample.state];
        const double weight = sample.weight * planner.scale;
        squared += weight * weight;
        if (state.phase[0]) continue;
        const int p = state.pos[0];
        Board board(planner.pool, sample.layout, state);
        for (int d = 0; d < 4; ++d) {
            if (!Pool::pass(board.edge[p][d], record.dash == d)) {
                if (p == state.pos[1]) wallCapture[d] += weight;
                continue;
            }
            const int q = step(p,d);
            if (board.item[q] >= 3 && board.item[q] <= 5) continue; // box pushing
            pass[d] += weight;
            if (board.ground[q] == 2) water[d] += weight;
            if (board.ground[q] == 3 && board.ground[board.exitTo[q]] == 3) gate[d] += weight;
        }
    }
    if (squared > 1./16.) return;
    bitset<4> eligible;
    for (int d = 0; d < 4; ++d)
        eligible[d] = (wallCapture[d] >= .05 && pass[d] >= .05) ||
                      (water[d] >= .05 && gate[d] >= .05);
    if (eligible.none()) return;

    BeliefSearch belief(planner);
    EndSearch finish(belief);
    finish.horizon = min(11, remaining);
    finish.run();
    const int best = int(max_element(finish.value.begin(),finish.value.end()) - finish.value.begin());
#ifdef KUANSONG_OUTCOME_CONSENSUS
    const int parent = int(original-labels.begin());
    if (best == 4 || best == parent || !eligible[best] || !soleFinishLeader(finish.value,best)) return;
    const auto full = finish.value;
    array<double,2> gains{};
    if (!bothHalvesPrefer(finish,best,gains,parent)) return;
    finish.value = full;
    const string reason = "整组及两个分开的布局样本都优先选择此方向，两组相对原动作的折扣终局值分别增加 " +
        to_string(gains[0]) + "、" + to_string(gains[1]) + "。先试一步再判断捕捉或逃生。";
#else
    // Use the same absolute and relative hurdles as the parent's later rolling search.
    if (best == 4 || !eligible[best] || finish.value[best] <= .35 ||
        finish.value[best] <= finish.value[original-labels.begin()] + .14) return;

    const bool splitWall = wallCapture[best] >= .05 && pass[best] >= .05;
    const string reason = splitWall ?
        "相容布局中，这一步遇墙可能原地捕捉，也可能通行。合并撞墙结果和通行后的终局路线，先试一步。" :
        "相容布局中，此方向的啪嗒声可能来自水洼或双向传送门。按后续可见回执比较两条路线，先试一步。";
#endif
    result["action"] = labels[best];
    result["reason"] = reason;
    calculation["rows"].push_back({{"name","按后续回执分支的当轮终局值"},{"values",finish.value}});
    calculation["stages"].push_back({{"name","终局分歧试探"},{"action",labels[best]},{"reason",reason}});
}

} // namespace night
