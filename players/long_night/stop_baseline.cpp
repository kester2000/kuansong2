#include <iostream>
#include <string>
#include <nlohmann/json.hpp>
#include "../../contracts/gen/protocol.hpp"

using nlohmann::json;

int main() {
    std::string line;
    while (std::getline(std::cin, line)) {
        try {
            const auto view = json::parse(line).get<kuansong::View>();
            if (view.version != 1 || view.game != "long_night" ||
                !view.can_act) return 2;
            const auto id = view.event_id;
            json response = {
                {"version", 1}, {"event_id", id}, {"action", "停止"},
                {"trace", {{"candidates", {{{"action", "停止"}, {"score", 0}}}},
                           {"rejected", json::array()}, {"evidence", {id}},
                           {"expected", "本座位结束当前行动轮"}}}
            };
            std::cout << response.dump() << std::endl;
        } catch (const json::exception& error) {
            std::cerr << error.what() << std::endl;
            return 2;
        }
    }
}
