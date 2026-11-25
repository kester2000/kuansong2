#pragma once

#include <array>
#include <bitset>
#include <string>

namespace reviewed_duel {

// Track the two public turn summaries, including whether each seat walked
// before stopping. A later round supplies direct evidence about that pair.
class StopHistory {
public:
    void observe(int round, const std::string& public_text);
    bool first_walked_and_stopped() const { return endings_[0] == 1; }
    bool continued_after_same_stops(bool second_walked) const;

private:
    int round_ = 0;
    std::array<int, 2> endings_{-1, -1};
    bool capture_ = false;
    std::bitset<4> continued_;
};

using Grid = std::array<double, 81>;
using Edges = std::array<std::array<double, 4>, 81>;

Grid pursuit_risk(const Grid& hunter, const Edges& pass, const Grid& onward,
                  const std::array<int, 2>& audible_positions);

}  // namespace reviewed_duel
