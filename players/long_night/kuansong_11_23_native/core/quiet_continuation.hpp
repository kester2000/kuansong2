#pragma once

namespace night {

inline void considerQuietContinuation(const Planner& planner, int remaining, const json& legal,
                                      json& result, json& calculation) {
    const auto& worlds = planner.worlds;
    const auto& record = planner.rec;
    if (record.round < 2 || remaining <= 0 || worlds.valid != 160) return;
    const auto original = find(labels.begin(), labels.begin()+4, result.at("action").get<string>());
    if (original == labels.begin()+4) return;
    const int parent = int(original-labels.begin());
    for (const auto& sample : worlds.samples) {
        const auto& state = worlds.states[sample.state];
        const int p = state.pos[0], q = step(p,parent);
        if (state.phase[0] || p == state.pos[1]) return;
        const int wall = planner.pool.wallType(state,sample.layout.id[slot(p)],sample.layout.id[slot(q)],p,parent);
        if (Pool::pass(wall,record.dash == parent)) return;
    }

    BeliefSearch belief(planner);
    array<bool,4> quiet{};
    for (int d = 0; d < 4; ++d) {
        if (d == parent || find(legal.begin(),legal.end(),labels[d]) == legal.end()) continue;
        quiet[d] = all_of(belief.boards.begin(),belief.boards.end(),[&](const Scenario& s) {
            const int next = s.go[s.start][d];
            if (next < 0) return false;
            const int tone = s.observed(next,s.start);
            return tone != WET && tone != GRASS && tone != BERRY;
        });
    }
    if (none_of(quiet.begin(),quiet.end(),[](bool open) { return open; })) return;
    EndSearch finish(belief);
    finish.horizon = min(11,remaining);
    finish.run();
    int best = -1;
    for (int d = 0; d < 4; ++d)
        if (quiet[d] && finish.value[d] > 0 && (best < 0 || finish.value[d] > finish.value[best]))
            best = d;
    if (best < 0) return;
    const string reason = "相容样本中原方向都会空撞交权。改走这一步，各样本均可通行且没有水声、草声或浆果声，仍有机会在本轮逃生或捕捉。";
    result["action"] = labels[best];
    result["reason"] = reason;
    calculation["stages"].push_back({{"name","空撞前比较安静通路"},{"action",labels[best]},
        {"reason",reason},{"parent",*original},{"horizon",finish.horizon},{"finish_value",finish.value[best]}});
}

} // namespace night
