#pragma once

namespace night {

// Use directions actually announced in the last completed rival turn. Try a
// common suffix across all samples, so each layout cannot choose its own plan.
inline int trailFinish(const Planner& planner, int remaining) {
    const Record& record = planner.rec;
    if (record.round < 2 || remaining < 2 || !record.fromStart || record.recovery ||
        planner.worlds.valid < 24) return -1;
    vector<int> trail, current;
    for (const auto& e : record.events) {
        if (!e.actor) continue;
        if (e.kind == MOVE && e.tone >= 0) current.push_back(e.arg);
        if (e.kind == ENDTURN) {
            trail = move(current);
            current.clear();
            if (e.arg == 2) trail.clear();
        }
    }
    int limit = min({8, remaining, int(trail.size())});
    if (limit < 2) return -1;
    array<double, 9> success{};
    double total = 0, squared = 0, alreadyTogether = 0;
    for (const auto& sample : planner.worlds.samples) {
        const auto& state = planner.worlds.states[sample.state];
        double w = sample.weight;
        total += w;
        squared += w*w;
        if (state.phase[0] || state.phase[1]) continue;
        if (state.pos[0] == state.pos[1]) {
            alreadyTogether += w;
            continue;
        }
        Board board(planner.pool, sample.layout, state);
        for (int length = 1; length <= limit; ++length) {
            int p = state.pos[0], phase = 0, dash = record.dash;
            auto parity = state.parity;
            bool viable = true;
            for (auto i = trail.end()-length; i != trail.end(); ++i) {
                int d = *i;
                if (phase == 2) { phase = 1; continue; }
                const bool emerging = phase == 1;
                if (emerging) {
                    p = board.exitTo[p];
                    phase = 0;
                } else {
                    if (!Pool::pass(board.edge[p][d], dash == d)) { viable = false; break; }
                    p = step(p,d);
                }
                dash = d;
                int ground = board.ground[p], item = board.item[p];
                // Leave routes with switches, boxes or changing one-way portals
                // to the general planner. Bilateral portals spend two commands in transit.
                if ((item >= 2 && item <= 5) || ground == 7 ||
                    (ground == 3 && board.ground[board.exitTo[p]] != 3)) { viable = false; break; }
                if (ground == 4) { success[length] += w; viable = false; break; }
                int bit = 1 << loc(p);
                if (ground == 5 && (parity[slot(p)] & bit)) {
                    if (p == state.pos[1]) success[length] += w;
                    viable = false;
                    break;
                }
                parity[slot(p)] ^= bit;
                if (!emerging && ground == 3) phase = 2;
            }
            if (viable && !phase && p == state.pos[1]) success[length] += w;
        }
    }
    if (total <= 0 || total*total < 16*squared || alreadyTogether >= .25*total) return -1;
    // Compare every complete suffix, including the one-command alternative,
    // then issue just the first step and re-evaluate after its real receipt.
    int best = 1;
    for (int n = 2; n <= limit; ++n)
        if (success[n] > success[best]) best = n;
    if (success[best] < .55*total || success[best]-alreadyTogether < .30*total) return -1;
    return trail[trail.size()-best];
}

} // namespace night
