#pragma once
#include <cstdint>
#include <optional>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>
namespace kuansong {
struct TraceCandidatesItem {
    std::string action;
    double score;
};
inline void from_json(const nlohmann::json& source, TraceCandidatesItem& value) {
    source.at("action").get_to(value.action);
    source.at("score").get_to(value.score);
}

struct TraceRejectedItem {
    std::string action;
    std::string reason;
};
inline void from_json(const nlohmann::json& source, TraceRejectedItem& value) {
    source.at("action").get_to(value.action);
    source.at("reason").get_to(value.reason);
}

struct Trace {
    std::vector<TraceCandidatesItem> candidates;
    std::vector<TraceRejectedItem> rejected;
    std::vector<std::int64_t> evidence;
    std::string expected;
};
inline void from_json(const nlohmann::json& source, Trace& value) {
    source.at("candidates").get_to(value.candidates);
    source.at("rejected").get_to(value.rejected);
    source.at("evidence").get_to(value.evidence);
    source.at("expected").get_to(value.expected);
}

struct Action {
    std::int64_t version;
    std::int64_t event_id;
    std::string action;
    Trace trace;
};
inline void from_json(const nlohmann::json& source, Action& value) {
    source.at("version").get_to(value.version);
    source.at("event_id").get_to(value.event_id);
    source.at("action").get_to(value.action);
    source.at("trace").get_to(value.trace);
}

struct ViewObservationsItem {
    std::int64_t event_id;
    std::string scope;
    std::vector<nlohmann::json> parts;
};
inline void from_json(const nlohmann::json& source, ViewObservationsItem& value) {
    source.at("event_id").get_to(value.event_id);
    source.at("scope").get_to(value.scope);
    source.at("parts").get_to(value.parts);
}

struct View {
    std::int64_t version;
    std::string game;
    std::string seat;
    bool can_act;
    std::int64_t event_id;
    std::vector<ViewObservationsItem> observations;
    std::optional<std::int64_t> step;
    std::optional<std::string> walls;
    std::optional<std::int64_t> round;
    std::optional<std::vector<std::string>> block_pool;
    std::optional<std::int64_t> exits;
    std::optional<std::string> pool_confidence;
    std::optional<std::int64_t> target_position;
};
inline void from_json(const nlohmann::json& source, View& value) {
    source.at("version").get_to(value.version);
    source.at("game").get_to(value.game);
    source.at("seat").get_to(value.seat);
    source.at("can_act").get_to(value.can_act);
    source.at("event_id").get_to(value.event_id);
    source.at("observations").get_to(value.observations);
    if (source.contains("step") && !source.at("step").is_null())
        value.step = source.at("step").get<std::int64_t>();
    else value.step.reset();
    if (source.contains("walls") && !source.at("walls").is_null())
        value.walls = source.at("walls").get<std::string>();
    else value.walls.reset();
    if (source.contains("round") && !source.at("round").is_null())
        value.round = source.at("round").get<std::int64_t>();
    else value.round.reset();
    if (source.contains("block_pool") && !source.at("block_pool").is_null())
        value.block_pool = source.at("block_pool").get<std::vector<std::string>>();
    else value.block_pool.reset();
    if (source.contains("exits") && !source.at("exits").is_null())
        value.exits = source.at("exits").get<std::int64_t>();
    else value.exits.reset();
    if (source.contains("pool_confidence") && !source.at("pool_confidence").is_null())
        value.pool_confidence = source.at("pool_confidence").get<std::string>();
    else value.pool_confidence.reset();
    if (source.contains("target_position") && !source.at("target_position").is_null())
        value.target_position = source.at("target_position").get<std::int64_t>();
    else value.target_position.reset();
}

}
