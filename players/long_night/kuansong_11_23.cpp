#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <map>
#include <optional>
#include <regex>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

using nlohmann::json;

// The 1.0 release used a one-shot host. Keep its planner behind the 2.0 seat protocol.
json respond(json input);
#ifdef KUANSONG_ARENA
json arena_decision(const json& view);
#ifdef KUANSONG_WALL_DEPARTURE
std::optional<json> reconsider_opening_wall(const json& view,const json& incumbent);
#endif
std::optional<json> settlement_choice(const json& view,const std::string& action,const std::string& reason,
                                      double sample_equity,int settlement_step);
#endif

namespace {
const std::array<std::string, 5> actions{"上", "下", "左", "右", "停止"};

struct Observation {
    int id;
    bool private_message;
    std::string text;
    const json* parts;
};

std::vector<Observation> read_observations(const json& view) {
    std::vector<Observation> observations;
    for (const auto& entry : view.at("observations")) {
        const auto& parts = entry.at("parts");
        std::string text;
        for (const auto& part : parts) {
            if (part.contains("text")) text += part.at("text").get<std::string>();
        }
        observations.push_back({entry.at("event_id"), entry.at("scope") == "private", std::move(text), &parts});
    }
    return observations;
}

std::map<std::string, int> player_numbers(const std::vector<Observation>& observations) {
    static const std::regex numbered(R"(\[([01])号(?:：|:)$)");
    std::map<std::string, int> seats;
    for (const auto& observation : observations) {
        if (observation.private_message) continue;
        std::smatch match;
        std::string previous;
        for (const auto& part : *observation.parts) {
            if (part.contains("mention") && std::regex_search(previous, match, numbered)) {
                seats[part.at("mention").get<std::string>()] = std::stoi(match[1]);
            }
            previous = part.value("text", "");
        }
    }
    return seats;
}

int sender_number(const Observation& observation, const std::map<std::string, int>& seats) {
    for (const auto& part : *observation.parts) {
        if (part.contains("mention")) {
            auto found = seats.find(part.at("mention").get<std::string>());
            if (found != seats.end()) return found->second;
        }
    }
    return -1;
}

void restore_end_of_turn_order(std::vector<Observation>& observations, const std::map<std::string, int>& seats) {
    // The 2.0 referee can flush the command's reply after the callbacks announcing the next turn.
    // A numbered summary and the reply's actual issuer identify which turn owns that reply.
    int current = -1;
    std::array<std::optional<std::size_t>, 2> summaries;
    for (std::size_t index = 0; index < observations.size(); ++index) {
        const auto& item = observations[index];
        if (item.private_message) continue;
        if (item.text.find("在公屏选择方向") != std::string::npos) {
            current = sender_number(item, seats);
            if (current >= 0) summaries[current].reset();
        } else if (item.text.find("本回合的完整行动轨迹") != std::string::npos) {
            for (int seat = 0; seat < 2; ++seat) {
                if (item.text.starts_with("[" + std::to_string(seat) + "号]")) summaries[seat] = index;
            }
        } else if (item.text.find("[第 ") != std::string::npos &&
                   (item.text.find("移动") != std::string::npos || item.text.find("主动停止行动") != std::string::npos)) {
            const int sender = sender_number(item, seats);
            if (sender < 0 || !summaries[sender]) continue;
            const auto position = *summaries[sender];
            std::rotate(observations.begin() + position, observations.begin() + index, observations.begin() + index + 1);
            for (auto& summary : summaries) {
                if (summary && *summary >= position) ++*summary;
            }
        }
    }
}

json fragments(const Observation& observation, const std::map<std::string, int>& seats) {
    json result = json::array();
    for (const auto& part : *observation.parts) {
        if (part.contains("text")) {
            result.push_back({{"type", "text"}, {"text", part.at("text")}});
        } else if (part.contains("mention") && !observation.private_message) {
            const auto found = seats.find(part.at("mention").get<std::string>());
            if (found != seats.end()) {
                result.push_back({{"type", "mention"}, {"player_id", found->second}});
            }
        }
    }
    return result;
}

bool ready_pool(const json& pool) {
    static const std::regex block(R"((?:[1-9]|[1-4][0-9]|5[01]|E(?:[1-9]|1[0-6])))");
    std::vector<std::string> distinct;
    int exits = 0;
    for (const auto& id : pool) {
        const auto name = id.get<std::string>();
        if (!std::regex_match(name, block)) return false;
        if (std::find(distinct.begin(), distinct.end(), name) != distinct.end()) continue;
        distinct.push_back(name);
        exits += name.starts_with("E");
    }
    return distinct.size() <= 32 && exits > 0 && distinct.size() - exits >= 8;
}

struct Checkpoint {
    int round;
    int step;
    std::string action;
    std::vector<int> prefix;
    json memory;
};

json response(const json& view, const std::string& action, json scores, const std::string& expected) {
    return {{"version", 1}, {"event_id", view.at("event_id")}, {"action", action},
            {"trace", {{"candidates", std::move(scores)}, {"rejected", json::array()},
                       {"evidence", {view.at("event_id")}}, {"expected", expected}}}};
}

json decide(const json& view, std::optional<Checkpoint>& checkpoint) {
#ifdef KUANSONG_FIELD_SPARRING
    return arena_decision(view);
#endif
#ifdef KUANSONG_ARENA
    // Only invoke the frozen duel solver for a confirmed original two-seat game.
    bool duel = false;
    for (const auto& entry : view.at("observations")) {
        if (entry.at("scope") != "public") continue;
        for (const auto& part : entry.at("parts")) {
            if (part.value("text","").find("本局游戏人数为 2 人，逃生舱数量为 1 个") != std::string::npos)
                duel = true;
        }
        if (duel) break;
    }
    if (!duel || !view.contains("block_pool") || !ready_pool(view.at("block_pool"))) {
        checkpoint.reset();
        return arena_decision(view);
    }
#endif
    const auto& pool = view.at("block_pool");
    const int round = view.at("round");
    const int step = view.at("step").get<int>() + 1;
#ifdef KUANSONG_LONG_TURN
    constexpr int turnBudget=24;
#else
    constexpr int turnBudget=12;
#endif
    auto observations = read_observations(view);
    const auto seats = player_numbers(observations);
    const auto seat_id = view.at("seat").get<std::string>();
    const auto seat_position = seats.find(seat_id);
    if (seat_position == seats.end() || round < 1 || step > turnBudget+1 ||
        view.at("exits") != 1 || !ready_pool(pool)) {
        return response(view, "停止", json::array(), "座位、区块池或回合信息不足，结束本次行动。");
    }

    const int seat = seat_position->second;
    const int turn = (round - 1) * 2 + seat + 1;
    restore_end_of_turn_order(observations, seats);
    json public_messages = json::array();
    json private_messages = json::array();
    std::vector<int> prefix;
    for (const auto& observation : observations) {
        auto parts = fragments(observation, seats);
        if (parts.empty()) continue;
        prefix.push_back(observation.id);
        json message = {{"seq", prefix.size()}, {"fragments", std::move(parts)}};
        if (observation.private_message) {
            message["channel"] = "private";
            message["recipient"] = seat;
            private_messages.push_back(std::move(message));
        } else {
            message["channel"] = "public";
            message["recipient"] = nullptr;
            public_messages.push_back(std::move(message));
        }
    }

    json input{{"protocol", "long-night-host-v1"}, {"player_id", seat}, {"current_player", seat},
               {"allow_batch", true}, {"over", false}, {"round", round}, {"turn_id", turn},
               {"mode", "幻变"}, {"player_count", 2}, {"cursor", prefix.size() + 1},
               {"public_messages", std::move(public_messages)}, {"private_messages", std::move(private_messages)},
               {"legal_actions", step > turnBudget ? json::array({"停止"}) : json(actions)},
               {"memory", {{"pool", pool}, {"turn", turn}, {"requests", step - 1}}}};
    if (checkpoint && (checkpoint->round < round || (checkpoint->round == round && checkpoint->step < step)) &&
        checkpoint->prefix.size() <= prefix.size() &&
        std::equal(checkpoint->prefix.begin(), checkpoint->prefix.end(), prefix.begin())) {
        input["previous_cursor"] = checkpoint->prefix.size() + 1;
        input["previous_memory"] = checkpoint->memory;
        input["previous_batch"] = {{"round", checkpoint->round}, {"step", checkpoint->step}, {"command", checkpoint->action}};
    }

#ifdef KUANSONG_SAMPLED_SETTLEMENT
#ifdef KUANSONG_RULE_207
    input["estimate_settlement"] = seat == 1 && step == 1;
#else
    input["estimate_settlement"] = seat == 1;
#endif
#endif
#ifdef KUANSONG_SETTLEMENT_STEP
#ifndef KUANSONG_RULE_207
    input["compare_settlement_step"] = step <= 12;
#endif
#endif
#ifdef KUANSONG_TRY_FINISH
    input["compare_finish"]=true;
#endif
#ifdef KUANSONG_FRESH_POSTERIOR
    input.erase("previous_memory");
#endif
#ifdef KUANSONG_LONG_TURN
    input["extended_turn"]=true;
#ifdef KUANSONG_ROLLING_FINISH
    input["rolling_finish"]=true;
#endif
#endif
    json result = respond(std::move(input));
    auto action = result.at("action").get<std::string>();
    if (action != "停止" && action.size() > std::size_t(turnBudget+1 - step) * 3) {
        action = step > turnBudget ? "停止" : action.substr(0, 3);
    }
#ifdef KUANSONG_ARENA
    if (step<=12) {
        if (auto terminal=settlement_choice(view,action,result.value("reason",""),
                    result.value("settlement_equity",-1.),result.value("settlement_step",-1))) {
            checkpoint.reset();
            return std::move(*terminal);
        }
    }
#endif
    checkpoint = Checkpoint{round, step, action, std::move(prefix), std::move(result.at("memory"))};

    json scores = json::array();
    const auto& rows = result.at("analysis").at("calculation").at("rows");
    if (!rows.empty()) {
        const auto& values = rows.back().at("values");
        for (std::size_t index = 0; index < actions.size(); ++index) {
            const double value = values.at(index);
            if (std::isfinite(value)) scores.push_back({{"action", actions[index]}, {"score", value}});
        }
    }
    return response(view, action, std::move(scores), result.value("reason", "执行 11 月 23 日策略选定的动作。"));
}
}  // namespace

int main() {
    std::optional<Checkpoint> memory;
    std::string line;
    while (std::getline(std::cin, line)) {
        try {
            const auto view = json::parse(line);
            auto decision = decide(view, memory);
#ifdef KUANSONG_WALL_DEPARTURE
            if (auto alternate = reconsider_opening_wall(view,decision)) {
                decision = std::move(*alternate);
                memory.reset();
            }
#endif
            std::cout << decision.dump() << std::endl;
        } catch (const std::exception& error) {
            std::cerr << error.what() << '\n';
            return 1;
        }
    }
}
