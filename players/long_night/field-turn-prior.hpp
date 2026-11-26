#pragma once
#include <array>

namespace field_turns {
// Laplace-smoothed directional counts from 22 online duels. The two
// perpendicular directions share the fitted turn weight equally.
inline std::array<double,5> direction_weights(int last,int step) {
#ifdef KUANSONG_LONGITUDINAL_PRIOR
    // 621 verified choices from the 49 earlier same-mode duels.
    if(last<0 || last>=4)return {35,29,25,28,2};
    const std::array<double,4> relative=step==1?std::array<double,4>{38,10,33,1}:
                                               std::array<double,4>{167,70,81,3};
#else
    if(last<0 || last>=4)return {15,10,22,15,2};
    const std::array<double,4> relative=step==1?std::array<double,4>{19,4,16.5,2}:
                                               std::array<double,4>{86,38,37,8};
#endif
    std::array<double,5> result{};
    for(int d=0;d<4;++d)result[d]=relative[d==last?0:d==(last^1)?1:2];
    result[4]=relative[3];
    return result;
}
}
