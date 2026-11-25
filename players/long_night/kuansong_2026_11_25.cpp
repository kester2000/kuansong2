#include "duel_handover.hpp"

#include <algorithm>
#include <cmath>
#include <string_view>

namespace reviewed_duel {

void StopHistory::observe(int round, const std::string& text) {
    if (round != round_) {
        if (round == round_ + 1 && !capture_ && endings_[0] >= 0 && endings_[1] >= 0)
            continued_.set(2 * endings_[0] + endings_[1]);
        round_ = round;
        endings_.fill(-1);
        capture_ = false;
    }
    if (text.find("被捕捉！") != text.npos || text.find("首轮玩家保护") != text.npos)
        capture_ = true;

    for (int seat = 0; seat < 2; ++seat) {
        const std::string_view heading = seat == 0 ? "[0号]玩家本回合的完整行动轨迹" :
                                                      "[1号]玩家本回合的完整行动轨迹";
        if (!text.starts_with(heading)) continue;
        if (text.find("(停止)") == text.npos || text.find("捕捉") != text.npos) {
            endings_[seat] = -1;
            return;
        }
        const bool moved = text.find("↑") != text.npos || text.find("↓") != text.npos ||
                           text.find("←") != text.npos || text.find("→") != text.npos;
        endings_[seat] = moved ? 1 : 0;
        return;
    }
}

bool StopHistory::continued_after_same_stops(bool second_walked) const {
    return endings_[0] >= 0 && continued_.test(2 * endings_[0] + int(second_walked));
}

namespace {

int neighbor(int p, int d) {
    constexpr int dr[]{-1, 1, 0, 0}, dc[]{0, 0, -1, 1};
    return ((p / 9 + dr[d] + 9) % 9) * 9 + (p % 9 + dc[d] + 9) % 9;
}

int bearing(int listener, int source) {
    auto sign = [](int a, int b) {
        const int distance = (a - b + 13) % 9 - 4;
        return (distance > 0) - (distance < 0);
    };
    return 3 * sign(source / 9, listener / 9) + sign(source % 9, listener % 9);
}

double exposure(int listener, const std::array<int, 2>& sounds) {
    // The rival observes directions, including our later quiet moves. Count
    // translations of the same public trail consistent with both bearings.
    int compatible = 0;
    for (int shift = 0; shift < 81; ++shift) {
        bool fits = true;
        for (int sound : sounds) {
            if (sound < 0) continue;
            const int translated = ((sound / 9 + shift / 9) % 9) * 9 + (sound % 9 + shift % 9) % 9;
            if (bearing(listener, sound) != bearing(listener, translated)) fits = false;
        }
        compatible += fits;
    }
    return 1. / std::sqrt(double(compatible));
}

}  // namespace

Grid pursuit_risk(const Grid& hunter, const Edges& pass, const Grid& onward,
                  const std::array<int, 2>& audible_positions) {
    Grid risk{};
    for (int start = 0; start < 81; ++start) {
        if (hunter[start] < .0001) continue;
        const double weight = hunter[start] * exposure(start, audible_positions);
        Grid reachable{}, frontier{};
        reachable[start] = frontier[start] = 1.;
        for (int step = 1; step <= 11; ++step) {
            Grid next{};
            for (int p = 0; p < 81; ++p) {
                if (frontier[p] < .001) continue;
                for (int d = 0; d < 4; ++d) {
                    const int q = neighbor(p, d);
                    const double reached = .93 * frontier[p] * pass[p][d];
                    if (reached <= reachable[q]) continue;
                    reachable[q] = reached;
                    next[q] = reached * onward[q];
                }
            }
            frontier = next;
        }
        // Same-square capture is resolved by the current player before the
        // rival gets control. Its benefit is counted separately by the caller.
        for (int p = 0; p < 81; ++p)
            if (p != start) risk[p] += weight * reachable[p];
    }
    return risk;
}

}  // namespace reviewed_duel
