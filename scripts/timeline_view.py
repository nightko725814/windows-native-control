"""Bounded timestamped history mosaic. No capture or input."""
from PIL import Image,ImageDraw
import numpy as np

def build_timeline(history,region=None,count=4):
    if not history:raise ValueError("no history")
    latest=history[-1];X,Y,W,H=latest.region
    x,y,w,h=map(int,region or latest.region)
    if w<1 or h<1 or x<X or y<Y or x+w>X+W or y+h>Y+H:raise ValueError("ROI outside scope")
    selected=[history[i] for i in sorted(set(np.linspace(0,len(history)-1,min(count,len(history)),dtype=int)))]
    if any(f.region!=latest.region or f.identity!=latest.identity for f in selected):raise ValueError("scope mismatch")
    cellw=350;cellh=215
    sheet=Image.new("RGB",(cellw*2,cellh*((len(selected)+1)//2)),"#161a22");draw=ImageDraw.Draw(sheet)
    offsets=[]
    for i,f in enumerate(selected):
        left=(i%2)*cellw;top=(i//2)*cellh;dt=round((f.at-latest.at)*1000);offsets.append(dt)
        im=f.image.crop((x-X,y-Y,x-X+w,y-Y+h)).convert("RGB");im.thumbnail((cellw-12,cellh-25))
        sheet.paste(im,(left+6,top+21));draw.text((left+6,top+5),f"t {dt:+d} ms (context only)",fill="white")
    return sheet,offsets
