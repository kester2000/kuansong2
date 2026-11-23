#pragma once

#include <array>
#include <map>
#include <nlohmann/json.hpp>
#include <optional>
#include <regex>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace kuansong_old_history {
using Position = std::pair<int, int>;
using Edge = std::pair<Position, int>;
using nlohmann::json;

struct TurnProgress {
    static constexpr int repeats_before_redirect = 3;

    std::set<Edge> traversed;
    std::set<std::pair<Position, std::string>> terrain_receipts;
    std::map<std::tuple<Position, int, int>, int> repeats;
    int previous_direction = -1;

    void learned() { repeats.clear(); }

    void moved(Position from, int direction, Position to, const std::string& receipt) {
        const bool new_edge = traversed.emplace(from, direction).second;
        bool new_terrain = false;
        for (const std::string clue : {"移动进入【树丛】", "移动发出【啪嗒声】", "【浆果丛】"}) {
            if (receipt.find(clue) != std::string::npos) {
                new_terrain |= terrain_receipts.emplace(to, clue).second;
            }
        }
        if (new_edge || new_terrain) {
            learned();
        } else {
            ++repeats[{from, previous_direction, direction}];
        }
        previous_direction = direction;
    }

    bool would_repeat(Position from, int direction) const {
        const auto found = repeats.find({from, previous_direction, direction});
        return found != repeats.end() && found->second >= repeats_before_redirect;
    }
};

struct History {
    int seat = -1;
    int round = 0;
    int row = 0;
    int col = 0;
    std::set<Position> visited{{0, 0}};
    std::set<Position> round_visited{{0, 0}};
    std::vector<int> directions;
    std::map<Edge, bool> permanent_edges;
    std::map<Position, std::string> observed_walls;
    std::optional<Position> enemy_sound;
    std::optional<Position> sound_bearing;
    std::optional<Position> sound_origin;
    TurnProgress progress;
};

inline const std::array<std::string, 4> direction_names{"上", "下", "左", "右"};
inline constexpr std::array<Position, 4> offsets{{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}};

inline Position move(Position start, int direction) {
    return {(start.first + offsets[direction].first + 9) % 9,
            (start.second + offsets[direction].second + 9) % 9};
}

inline History read(const json& view) {
    History history;
    std::map<std::string, int> seats;
    const std::string self = view.at("seat");
    const int current_round = view.value("round", 0);
    static const std::regex seat_marker(R"(\[([01])号(?:：|:)$)");
    static const std::regex round_marker(R"(主阶段 >> 第 ([0-9]+) 回合)");
    static const std::regex numbered_sound(R"(^\[([01])号\(第([0-9]+)步\)\])");
    static const std::regex move_number(R"(\[第 ([0-9]+) 步\])");
    static const std::regex wall_pattern(R"((?:空|墙){4})");
    const auto& events = view.at("observations");
    for (const auto& event : events) {
        if (event.at("scope") != "public") continue;
        std::string previous;
        for (const auto& part : event.at("parts")) {
            std::smatch numbered;
            if (part.contains("mention") && std::regex_search(previous, numbered, seat_marker)) {
                seats[part.at("mention").get<std::string>()] = std::stoi(numbered[1]);
            }
            previous = part.value("text", "");
        }
    }
    if (const auto seat = seats.find(self); seat != seats.end()) history.seat = seat->second;

    Position current{0, 0};
    std::string active;
    int round = 0;
    int sound_round = -1;
    int sound_step = -1;
    for (const auto& event : events) {
        std::string text, mentioned;
        for (const auto& part : event.at("parts")) {
            text += part.value("text", "");
            if (mentioned.empty() && part.contains("mention")) mentioned = part.at("mention");
        }
        const auto has = [&](const std::string& token) { return text.find(token) != std::string::npos; };
        std::smatch match;
        if (event.at("scope") == "private") {
            const auto earlier_bearing = history.sound_bearing;
            const auto earlier_origin = history.sound_origin;
            if ((has("四周墙壁") || has("我的墙壁")) && std::regex_search(text, match, wall_pattern)) {
                auto& known_walls = history.observed_walls[current];
                if (known_walls != match.str()) {
                    known_walls = match.str();
                    history.progress.learned();
                }
            }
            const bool stamped = std::regex_search(text, match, numbered_sound);
            if (stamped && history.seat >= 0 && std::stoi(match[1]) == history.seat) continue;
            const int step = stamped ? std::stoi(match[2]) : -1;
            const std::array<std::string, 9> bearings{"左上", "正上", "右上", "正左", "同格", "正右", "左下", "正下", "右下"};
            for (std::size_t index = 0; index < bearings.size(); ++index) {
                if (has("来自【" + bearings[index] + "方】")) {
                    history.sound_bearing = {int(index / 3) - 1, int(index % 3) - 1};
                    history.sound_origin = current;
                    if (index == 4) {
                        history.enemy_sound = current;
                        sound_round = round;
                        sound_step = step;
                    }
                    else history.enemy_sound.reset();
                    break;
                }
            }
            if (has("同一片液体里") || has("进入了你所在的树丛") || has("两个人，狭小的隔间")) {
                history.enemy_sound = current;
                history.sound_bearing = {0, 0};
                history.sound_origin = current;
                sound_round = round;
                sound_step = step;
            }
            if (history.sound_bearing != earlier_bearing || history.sound_origin != earlier_origin) {
                history.progress.learned();
            }
            continue;
        }
        if (std::regex_search(text, match, round_marker)) {
            round = std::stoi(match[1]);
            if (round == current_round) {
                history.directions.clear();
                history.round_visited = {current};
            }
        }
        if (has("在公屏选择方向")) {
            active = mentioned;
            if (active == self) history.progress = {};
        }
        if (has("首轮玩家保护") || (mentioned == self && has("被随机传送至地图其他地方"))) {
            current = {0, 0};
            history.visited = {current};
            history.round_visited = {current};
            history.directions.clear();
            history.permanent_edges.clear();
            history.observed_walls.clear();
            history.enemy_sound.reset();
            history.sound_bearing.reset();
            history.sound_origin.reset();
            history.progress = {};
            continue;
        }
        if (!has("[第 ") || !has(" 移动")) continue;
        const std::string& actor = mentioned.empty() ? active : mentioned;
        if (actor != self) {
            // Carry a same-cell fix only until the target next moves. Keep the sector
            // as weak evidence so the policy can treat stale noise separately.
            if (!has("碰撞【墙壁】") && !has("尝试向")) {
                const bool own_receipt = sound_round == round && sound_step >= 0 &&
                    std::regex_search(text, match, move_number) && std::stoi(match[1]) == sound_step;
                if (!own_receipt) history.enemy_sound.reset();
            }
            continue;
        }
        for (int direction = 0; direction < 4; ++direction) {
            if (!has("向 " + direction_names[direction] + " 移动")) continue;
            if (has("碰撞【墙壁】") || has("尝试向")) {
                if (has("永久墙壁")) history.permanent_edges[{current, direction}] = false;
                break;
            }
            const auto next = move(current, direction);
            history.permanent_edges[{current, direction}] = true;
            history.permanent_edges[{next, direction ^ 1}] = true;
            if (round == current_round && active == self) {
                history.progress.moved(current, direction, next, text);
                if (has("传送至") || has("按钮触发") || has("门的状态发生变化")) {
                    history.progress.learned();
                }
            }
            current = next;
            history.visited.insert(current);
            if (round == current_round) {
                history.directions.push_back(direction);
                history.round_visited.insert(current);
            }
            break;
        }
    }
    history.round = current_round;
    history.row = current.first;
    history.col = current.second;
    return history;
}
}  // namespace kuansong_old_history
