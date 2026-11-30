"""Plot each player's verified second-round route in the 6641 duel."""
import argparse
import json
from pathlib import Path

from math import hypot
from PIL import Image,ImageDraw,ImageFont


def draw(routes,output,font):
    case=routes["6641"]
    turns=case["turns"][-2:]
    image=Image.new("RGB",(1380,820),"white")
    draw=ImageDraw.Draw(image)
    fonts={s:ImageFont.truetype(str(font),s) for s in (17,20,23,26,37)}
    def label(x,y,value,size,color="#162631"):
        draw.text((x,y),value,fill=color,font=fonts[size],anchor="mm")
    label(690,44,"6641 局　两人先后走过同一扇传送门",37)
    label(690,98,"第二回合，图中坐标为行、列。圆内数字是各自回合的步数。",23)
    cell=58
    top=192
    for left,t,color,marks in zip((110,800),turns,["#145b96","#ad432a"],[(0,4,7,9,11),(0,8,10,12)]):
        label(left+4.5*cell,151,t["role"]+"　"+("主动停步" if t["role"]=="宽松" else "跟进并停步捕捉"),26,color)
        for i in range(10):
            shade="#c7d0d6" if i%3==0 else "#e7ebed"
            stroke=3 if i%3==0 else 1
            draw.line((left,top+i*cell,left+9*cell,top+i*cell),fill=shade,width=stroke)
            draw.line((left+i*cell,top,left+i*cell,top+9*cell),fill=shade,width=stroke)
            if i<9:
                label(left+(i+.5)*cell,top-16,str(i+1),17)
                label(left-17,top+(i+.5)*cell,str(i+1),17)
        def xy(p):
            return (left+(p[1]-.5)*cell,top+(p[0]-.5)*cell)
        route=t["route"]
        for j,(p,q) in enumerate(zip(route,route[1:])):
            if p==q:continue
            x,y=xy(p)
            u,v=xy(q)
            length=hypot(u-x,v-y)
            dx,dy=(u-x)/length,(v-y)/length
            warp=t["in_transit"][j]==1
            if warp:
                for d in range(0,int(length),13):
                    end=min(length,d+6)
                    draw.line((x+d*dx,y+d*dy,x+end*dx,y+end*dy),fill="#8152a4",width=5)
            else:
                draw.line((x,y,u,v),fill=color,width=4)
                tx,ty=x+.72*(u-x),y+.72*(v-y)
                draw.polygon([(tx,ty),(tx-11*dx+5*dy,ty-11*dy-5*dx),
                              (tx-11*dx-5*dy,ty-11*dy+5*dx)],fill=color)
        for step in marks:
            x,y=xy(route[step])
            draw.ellipse((x-17,y-17,x+17,y+17),fill=color if step else "white",outline=color,width=3)
            label(x,y,str(step),20,"white" if step else color)
    label(690,768,"紫色点线连接入门格（4,7）和出门格（6,9）。两人最后都停在（5,8）。",23)
    image.save(output,optimize=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("routes","output","font"):parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    draw(json.loads(args.routes.read_text(encoding="utf-8")),args.output,args.font)
