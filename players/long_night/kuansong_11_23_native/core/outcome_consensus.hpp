#pragma once

namespace night {

// Hash the board and both starting cells, independent of the direction being
// tested. Repeated proposals for the same physical deal stay in the same half.
inline int outcomeHalf(const Sample& sample, const State& state) {
    uint32_t hash = 2166136261u;
    for (int id : sample.layout.id) hash = (hash ^ uint32_t(id)) * 16777619u;
    for (int p : state.startPos) hash = (hash ^ uint32_t(p)) * 16777619u;
    return int(hash >> 31);
}

inline bool soleFinishLeader(const array<double,5>& values, int direction) {
    for (int i = 0; i < int(values.size()); ++i)
        if (i != direction && values[direction] <= values[i] + 1e-9) return false;
    return true;
}

inline bool bothHalvesPrefer(EndSearch& finish, int direction, array<double,2>& gains, int original) {
    const BeliefSearch& belief = finish.belief;
    array<vector<RouteState>,2> rows;
    array<double,2> mass{}, squared{};
    for (int i = 0; i < int(belief.boards.size()); ++i) {
        const auto& scenario = belief.boards[i];
        int h = outcomeHalf(belief.pl.worlds.samples[i], scenario.w);
        rows[h].push_back({i,scenario.start});
        mass[h] += scenario.weight;
        squared[h] += scenario.weight * scenario.weight;
    }
    for (int h = 0; h < 2; ++h) {
        if (mass[h] <= 0 || mass[h]*mass[h] < 8.*squared[h]) return false;
        finish.value.fill(0);
        finish.search(rows[h],finish.horizon,0);
        auto values = finish.value;
        for (double& v : values) v /= mass[h];
        if (!soleFinishLeader(values,direction)) return false;
        gains[h] = values[direction] - values[original];
    }
    return true;
}

} // namespace night
