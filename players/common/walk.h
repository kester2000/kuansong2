#pragma once
#include <iostream>
#include <random>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>

inline int walk(bool avoid_walls) {
    using nlohmann::json;
    std::mt19937 generator(42);
    const std::vector<std::string> directions{"上","下","左","右"};
    for (std::string line; std::getline(std::cin, line);) {
        try {
            auto view = json::parse(line);
            if (view.at("version") != 1 || view.at("game") != "long_night" ||
                view.at("can_act") != true) return 2;
            auto walls = view.value("walls", json(nullptr));
            json candidates = json::array(), rejected = json::array();
            std::vector<std::string> possible;
            for (size_t i = 0; i < directions.size(); ++i) {
                if (avoid_walls && walls.is_string() &&
                    walls.get<std::string>().substr(i * std::string("墙").size(), std::string("墙").size()) == "墙") {
                    rejected.push_back({{"action",directions[i]},{"reason","当前私信已确认该方向有墙"}});
                } else {
                    possible.push_back(directions[i]);
                    candidates.push_back({{"action",directions[i]},{"score",1}});
                }
            }
            bool stop = possible.empty() || view.value("step", 0) >= 3;
            candidates.push_back({{"action","停止"},{"score",stop ? 2 : 0}});
            std::string action = stop ? "停止" : possible[generator() % possible.size()];
            json response = {{"version",1},{"event_id",view.at("event_id")},{"action",action},
                {"trace",{{"candidates",candidates},{"rejected",rejected},{"evidence",{view.at("event_id")}},
                    {"expected",stop ? "本座位结束当前行动轮" : "移动一步"}}}};
            std::cout << response.dump() << std::endl;
        } catch (const std::exception& error) {
            std::cerr << error.what() << std::endl;
            return 2;
        }
    }
    return 0;
}
