#include <cerrno>
#include <cstdlib>
#include <iostream>
#include <string>
#include <string_view>
#include <nlohmann/json.hpp>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

extern const char duel_start[], duel_end[], trio_start[], trio_end[], multi_start[], multi_end[];
#ifdef KUANSONG_EXACT_SEATS
void exact_policy(int, const char*&, const char*&);
#endif
extern char** environ;

int count_players(const std::string& line) {
    auto view = nlohmann::json::parse(line);
    constexpr std::string_view prefix = "本局游戏人数为 ";
    for (const auto& observation : view.at("observations")) {
        if (observation.at("scope") != "public") continue;
        for (const auto& part : observation.at("parts")) {
            auto text = part.value("text", std::string{});
            auto position = text.find(prefix);
            if (position == std::string::npos) continue;
            auto number = position + prefix.size();
            char* end;
            auto count = std::strtol(text.c_str() + number, &end, 10);
            if (end != text.c_str() + number && count > 0 && count <= 8) return count;
        }
    }
    throw std::runtime_error("missing public player count");
}

bool write_all(int fd, std::string_view message) {
    while (!message.empty()) {
        auto bytes = write(fd, message.data(), message.size());
        if (bytes < 0 && errno == EINTR) continue;
        if (bytes <= 0) return false;
        message.remove_prefix(bytes);
    }
    return true;
}

int main() {
    try {
        std::string request;
        if (!std::getline(std::cin, request)) return 0;
        const int count = count_players(request);
        const char* begin = count == 2 ? duel_start : count == 3 ? trio_start : multi_start;
        const char* end = count == 2 ? duel_end : count == 3 ? trio_end : multi_end;
#ifdef KUANSONG_EXACT_SEATS
        exact_policy(count,begin,end);
#endif
        int binary = memfd_create("kuansong-strategy", MFD_CLOEXEC);
        int input[2], output[2];
        if (binary < 0 || !write_all(binary, {begin, static_cast<size_t>(end-begin)})
                || pipe(input) || pipe(output)) return 1;
        auto child = fork();
        if (child < 0) return 1;
        if (child == 0) {
            if (dup2(input[0], STDIN_FILENO) < 0 || dup2(output[1], STDOUT_FILENO) < 0) _exit(1);
            close(input[0]); close(input[1]); close(output[0]); close(output[1]);
            char name[] = "kuansong-strategy";
            char* argv[] = {name, nullptr};
            fexecve(binary, argv, environ);
            _exit(1);
        }
        close(binary); close(input[0]); close(output[1]);
        auto* replies = fdopen(output[0], "r");
        char* reply = nullptr;
        size_t capacity = 0;
        bool ok = replies != nullptr;
        do {
            if (!ok || !write_all(input[1], request) || !write_all(input[1], "\n")
                    || getline(&reply, &capacity, replies) < 0) {
                ok = false;
                break;
            }
            std::cout << reply << std::flush;
        } while (std::getline(std::cin, request));
        close(input[1]);
        if (replies) fclose(replies);
        free(reply);
        int status = 0;
        pid_t waited;
        do {
            waited = waitpid(child, &status, 0);
        } while (waited < 0 && errno == EINTR);
        return ok && waited == child && WIFEXITED(status) && WEXITSTATUS(status) == 0 ? 0 : 1;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
