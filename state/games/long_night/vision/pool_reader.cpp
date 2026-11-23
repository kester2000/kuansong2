// Decode the public block sheet and match its ordered thumbnails to the official signatures.
#include <png.h>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <set>

using namespace std;
using json=nlohmann::json;
using Color=array<int,3>;
using Signature=array<Color,30>;
filesystem::path utf8Path(const string& s){
    return filesystem::path(u8string(s.begin(),s.end()));
}
struct Image {
    int width,height;
    vector<unsigned char> rgb;
    explicit Image(const string& filename){
        ifstream input(utf8Path(filename),ios::binary);
        vector<unsigned char> bytes((istreambuf_iterator<char>(input)),{});
        png_image img{};img.version=PNG_IMAGE_VERSION;
        if(!png_image_begin_read_from_memory(&img,bytes.data(),bytes.size()))throw runtime_error("无法读取开局 PNG");
        struct Cleanup { png_image& img; ~Cleanup(){png_image_free(&img);} } cleanup{img};
        if(uint64_t(img.width)*img.height>32000000)throw runtime_error("开局图尺寸过大");
        width=img.width;height=img.height;img.format=PNG_FORMAT_RGB;
        png_color white{255,255,255};
        rgb.resize(PNG_IMAGE_SIZE(img));
        if(!png_image_finish_read(&img,&white,rgb.data(),0,nullptr))throw runtime_error("开局 PNG 数据不完整");
    }
    Color pixel(int x,int y)const{
        int i=3*(clamp(y,0,height-1)*width+clamp(x,0,width-1));
        return {rgb[i],rgb[i+1],rgb[i+2]};
    }
    bool dark(int x,int y)const{
        Color c=pixel(x,y);return *max_element(c.begin(),c.end())<70;
    }
    Color average(double x,double y)const{
        Color sum{};
        for(int dy=-1;dy<=1;++dy)for(int dx=-1;dx<=1;++dx){
            Color c=pixel(lround(x)+dx,lround(y)+dy);
            for(int k=0;k<3;++k)sum[k]+=c[k];
        }
        for(auto& v:sum)v=(v+4)/9;
        return sum;
    }
};
struct Box {int x,y,w,h;};
vector<Box> boxes(const Image& image){
    vector<int> rows;
    for(int y=0;y<image.height;++y){
        int count=0;for(int x=0;x<image.width;x+=2)count+=image.dark(x,y);
        if(count>image.width*.15)rows.push_back(y);
    }
    if(rows.empty())return {};
    vector<pair<int,int>> cols;
    int first=-1,last=-1;
    for(int x=0;x<=image.width+12;++x){
        bool ink=false;
        for(int dy=0;x<image.width && dy<4 && rows[0]+dy<image.height;++dy)ink|=image.dark(x,rows[0]+dy);
        if(ink){if(first<0)first=x;last=x;}
        else if(first>=0 && x-last>12){
            if(last-first>60)cols.emplace_back(first,last-first+1);
            first=-1;
        }
    }
    if(cols.empty())return {};
    vector<int> widths;for(auto [x,w]:cols)widths.push_back(w);
    sort(widths.begin(),widths.end());int tile=widths[widths.size()/2],next=0;
    vector<Box> out;
    for(int y:rows){
        if(y<next)continue;
        auto near=lower_bound(rows.begin(),rows.end(),y+tile-8);
        if(near==rows.end()||*near>y+tile+8)continue;
        for(auto [x,w]:cols)if(w>=tile*.7)out.push_back({x,y,w,tile+1});
        next=y+tile+5;
    }
    return out;
}
Signature signature(const Image& img,Box box,int unit,int wall,int cell){
    Signature sig{};
    auto at=[&](int x,int y){return img.average(box.x+x*double(box.w)/unit,box.y+y*double(box.h)/unit);};
    for(int i=0;i<9;++i){
        int x=wall+cell*(i%3)+cell/2,y=wall+cell*(i/3)+cell/2;
        array<Color,4> votes{at(x-12,y-12),at(x+12,y-12),at(x-12,y+12),at(x+12,y+12)};
        int best=0;
        for(auto c:votes){
            int n=count(votes.begin(),votes.end(),c);
            if(n>best){best=n;sig[i]=c;}
        }
        sig[i+9]=at(x,y);
    }
    for(int i=0;i<6;++i){
        sig[18+i]=at(wall+cell*(i%2+1),wall+cell*(i/2)+cell/2);
        sig[24+i]=at(wall+cell*(i%3)+cell/2,wall+cell*(i/3+1));
    }
    return sig;
}
struct Choice {string id;int cost;};
using Ranks=vector<vector<Choice>>;
struct Fit {int cost=numeric_limits<int>::max(); vector<string> ids;};
Fit assign(const Ranks& ranks,int normals,int banned=-1,const string& id=""){
    // Costs in tenths avoid floating point ties when finding the best alternative.
    vector<Fit> prev;
    for(int i=0;i<int(ranks.size());++i){
        vector<Fit> next(ranks[i].size());
        for(size_t j=0;j<next.size();++j){
            auto& c=ranks[i][j];bool exit=c.id[0]=='E';
            if(exit!=(i>=normals)||(i==banned && c.id==id))continue;
            Fit best;
            if(i==0)best.cost=0;
            else for(const auto& f:prev)if(f.cost<best.cost &&
                (i==normals||stoi(f.ids.back().substr(exit))<stoi(c.id.substr(exit))))best=f;
            if(best.cost==numeric_limits<int>::max())continue;
            best.cost+=c.cost;best.ids.push_back(c.id);next[j]=move(best);
        }
        prev=move(next);
    }
    Fit best;for(auto& f:prev)if(f.cost<best.cost)best=move(f);
    return best;
}
json recognize(const json& q){
    ifstream signatures(utf8Path(q.at("signatures").get<string>()));
    json table=json::parse(signatures);
    Image image(q.at("image"));
    vector<string> pool=q.value("pool",vector<string>{});
    int normal=q.value("expanded",false)?16:12,exit=q.value("expanded",false)?6:4;
    if(!pool.empty()){
        int exits=count_if(pool.begin(),pool.end(),[](const string& s){return s.starts_with("E");});
        exit=min(exit,exits);normal=min(normal,int(pool.size())-exits);
    }
    auto locations=boxes(image);
    vector<Signature> observed;
    for(auto b:locations){
        if(int(observed.size())==normal+exit)break;
        observed.push_back(signature(image,b,table.at("unit"),table.at("wall"),table.at("cell")));
    }
    Fit best;Ranks bestRanks;string texture;
    if(int(observed.size())==normal+exit)for(auto& [name,blocks]:table.at("textures").items()){
        Ranks ranks(observed.size());
        for(auto& [id,block]:blocks.items()){
            if(id.starts_with("S") || (!pool.empty() && find(pool.begin(),pool.end(),id)==pool.end()))continue;
            Signature ref{};int index=0;
            for(const string key:{"terrain","icon","edges"})for(auto& color:block.at(key))ref.at(index++)=color.get<Color>();
            for(size_t i=0;i<observed.size();++i){
                int cost=0;
                for(size_t j=0;j<ref.size();++j){
                    int diff=0;for(int k=0;k<3;++k)diff+=abs(ref[j][k]-observed[i][j][k]);
                    if(diff>60)cost+=diff*(j<9?6:j<18?4:10);
                }
                ranks[i].push_back({id,cost});
            }
        }
        for(auto& row:ranks)stable_sort(row.begin(),row.end(),[](auto& a,auto& b){return a.cost<b.cost;});
        Fit fit=assign(ranks,normal);
        if(fit.cost<best.cost){best=move(fit);bestRanks=move(ranks);texture=name;}
    }
    json tiles=json::array(),warnings=json::array();
    if(best.ids.empty())return {{"ok",false},{"ids",json::array()},{"warnings",{"未读到与公开区块数相符的有序区块图。"}},{"confidence","low"}};
    bool weak=false;
    for(int i=0;i<int(best.ids.size());++i){
        const auto& id=best.ids[i];Fit alt=assign(bestRanks,normal,i,id);
        int margin=alt.ids.empty()?99999:lround((alt.cost-best.cost)/10.);
        weak|=margin<150;
        auto& row=bestRanks[i];
        auto chosen=find_if(row.begin(),row.end(),[&](auto& c){return c.id==id;});
        vector<string> candidates;for(auto& c:row){candidates.push_back(c.id);if(candidates.size()==3)break;}
        tiles.push_back({{"id",id},{"distance",lround(chosen->cost/10.)},{"margin",margin},{"candidates",candidates},{"position",i+1}});
    }
    if(weak)warnings.push_back("部分区块有近似图形，请核对候选编号。");
    string ids;for(const auto& id:best.ids){if(!ids.empty())ids+=" ";ids+=id;}
    return {{"ok",true},{"ids",best.ids},{"pool",ids},{"tiles",tiles},{"warnings",warnings},
        {"texture",texture},{"confidence",weak?"medium":"high"},{"imageWidth",image.width},{"imageHeight",image.height},
        {"normals",vector<string>(best.ids.begin(),best.ids.begin()+normal)},{"exits",vector<string>(best.ids.begin()+normal,best.ids.end())}};
}
int main(){
    try{json q;cin>>q;cout<<recognize(q).dump()<<'\n';}
    catch(const exception& e){cerr<<e.what()<<'\n';return 1;}
}
