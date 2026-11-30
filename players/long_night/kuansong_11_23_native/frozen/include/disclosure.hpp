#pragma once
// For each candidate trajectory, shift our entire trail against the rival's.
// Remove offsets incompatible with the sounds we publicly emitted and with
// terrain both trails publicly encountered. No opponent message is an input.
struct Disclosure {
    std::bitset<81> possible;
    std::array<unsigned char,81> tones[2]{};
    int observed[2]{},noises=0;
    bool everSound=false;
    Disclosure(){possible.set();}
    static int shifted(int p,int err){return coord(p/9+err/9,p%9+err%9);}
    static int unshifted(int p,int err){return coord(p/9-err/9,p%9-err%9);}
    void landmark(int a,int p,int tone){
        if(tone==TRAP||tone==BERRY)tone=GRASS;
        if(tone<0||tone>WET)return;
        int signal=tone+1;
        if(tones[a][p])return;
        tones[a][p]=signal;++observed[a];
        for(int err=1;err<81;++err)if(possible[err]){
            int other=a==0?shifted(p,err):unshifted(p,err);
            int existing=tones[1-a][other];
            if(existing&&existing!=signal)possible.reset(err);
        }
    }
    void sound(int p,int listener){
        int dir=directionCode(listener,p);++noises;
        for(int err=1;err<81;++err)if(possible[err]&&directionCode(listener,shifted(p,err))!=dir)possible.reset(err);
    }
#ifdef KUANSONG_PUBLIC_EDGES_207
    // A wall and a hedge can give the same result without momentum. Compare
    // two public attempts only when their sprint conditions also agree.
    unsigned char publicEdges[2][81][4]{};
    static unsigned edgeBit(bool sprint,bool blocked){return 1u<<(2*int(sprint)+int(blocked));}
    void filterEdges(std::bitset<81>& offsets,int actor,int p,int d,bool sprint,bool blocked)const{
        const unsigned incompatible=edgeBit(sprint,!blocked);
        for(int err=1;err<81;++err)if(offsets[err]){
            int other=actor==0?shifted(p,err):unshifted(p,err);
            if(publicEdges[1-actor][other][d]&incompatible)offsets.reset(err);
        }
    }
    void publicEdge(int actor,int p,int d,bool sprint,bool blocked){
        unsigned char bit=edgeBit(sprint,blocked);
        if(publicEdges[actor][p][d]&bit)return;
        filterEdges(possible,actor,p,d,sprint,blocked);
        publicEdges[actor][p][d]|=bit;
        publicEdges[actor][step(p,d)][d^1]|=bit;
    }
#endif
    double riskEstimate(int p,int listener,bool audible=false)const{
        int n=0,aligned=0,dir=directionCode(listener,p);
        for(int err=0;err<81;++err)if(possible[err]){
            if(audible&&directionCode(listener,shifted(p,err))!=dir)continue;
            ++n;
            if((err/9)%3==0&&(err%9)%3==0)++aligned;
        }
        double solved=(1-exp(-.16*observed[0]))*(.5+.5*(1-exp(-.25*observed[1])));
        double pin=(1-solved)/sqrt(max(1,n))+solved/sqrt(max(1,aligned));
        double trail=(1-exp(-.12*observed[0]))*(1-exp(-.12*observed[1]));
        return std::min(.97,pin+.26*trail);
    }
};
