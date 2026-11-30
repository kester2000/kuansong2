#pragma once

// Count only the exact public summary forms supported here. A sound can
// conceal a portal, so only the rival's upper bound accepts noisy steps.
bool quietSummary(std::string_view text, bool own, std::vector<int>& steps) {
    const std::array<std::string_view,4> arrows{"↑","↓","←","→"};
    while (!text.empty()) {
        if (text.front()=='\\' || text.front()=='\n' || text.front()=='\r' || text.front()==' ') {
            text.remove_prefix(1);
            continue;
        }
        if (text=="(停止)") return true;
        for (auto arrow : arrows)
            if (text == "("+std::string(arrow)+"撞)") return true;
        const bool loud=text.front()=='[';
        if (loud && own) return false;
        if (loud) text.remove_prefix(1);
        auto it=std::find_if(arrows.begin(),arrows.end(),[&](auto a){return text.starts_with(a);});
        if (it==arrows.end()) return false;
        text.remove_prefix(it->size());
        int count=1;
        if (loud) {
            if (!text.starts_with("啪嗒]")) return false;
            text.remove_prefix(std::string_view("啪嗒]").size());
        } else if (text.starts_with("×")) {
            text.remove_prefix(std::string_view("×").size());
            const auto parsed=std::from_chars(text.data(),text.data()+text.size(),count);
            if (parsed.ec!=std::errc{} || count<2 || count>81) return false;
            text.remove_prefix(parsed.ptr-text.data());
        }
        steps.insert(steps.end(),count,int(it-arrows.begin()));
    }
    // A truncated summary without a recognized ending supplies no bound.
    return false;
}

int quietLeadFloor(const std::vector<Message>& messages, int round) {
    if (round<2 || round>20) return 0;
    constexpr std::string_view marker="玩家本回合的完整行动轨迹：";
    int expectedSeat=0, expectedRound=1, position=40, rivalSteps=0;
    std::bitset<81> visited;
    bool opened=false;
    for (const auto& m : messages) {
        if (!m.public_message) continue;
        opened |= m.text.find("本局游戏人数为 2 人")!=m.text.npos;
        if (m.text.find("金币公示")!=m.text.npos || m.text.find("被捕捉！")!=m.text.npos ||
            m.text.find("被随机传送")!=m.text.npos) return 0;
        const auto start=m.text.find(marker);
        if (start==m.text.npos) continue;
        if (m.round!=expectedRound || expectedRound>=round || number(m.text,"[")!=expectedSeat) return 0;
        std::vector<int> directions;
        if (!quietSummary(std::string_view(m.text).substr(start+marker.size()),expectedSeat==0,directions)) return 0;
        if (expectedSeat==0) {
            for (int d : directions) { position=move(position,d); visited.set(position); }
        } else rivalSteps+=int(directions.size());
        expectedSeat=1-expectedSeat;
        if (expectedSeat==0) ++expectedRound;
    }
    if (!opened || expectedSeat!=0 || expectedRound!=round) return 0;
    auto exploration=[](int n) {
        return 4*std::min(n,3)+3*std::clamp(n-3,0,3)+2*std::clamp(n-6,0,3)+std::clamp(n-9,0,11);
    };
    int fewestBlocks=9;
    for (int dy=0; dy<3; ++dy) for (int dx=0; dx<3; ++dx) {
        std::bitset<9> blocks;
        for (int p=0; p<81; ++p) if (visited[p])
            blocks.set((wrap(p/9+dy)/3)*3+wrap(p%9+dx)/3);
        fewestBlocks=std::min(fewestBlocks,int(blocks.count()));
    }
    // Give every possible first-block bonus to the rival, and none to us.
    return exploration(int(visited.count()))+2*fewestBlocks-exploration(rivalSteps)-5*std::min(9,rivalSteps);
}
