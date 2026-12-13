"""Дополнительная визуализация именно записи ЛР № 13. Нужен Pillow и шрифты Windows."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def render(folder):
    header, *events = [json.loads(line) for line in
                       (folder/"walkthrough.cast").read_text(encoding="utf-8").splitlines()]
    frames, durations = [], []
    starts = [i for i, event in enumerate(events) if event[2].startswith("\x1b[2J\x1b[H")]
    if len(starts) != 11:
        raise ValueError("Ожидается запись из 11 шагов")
    ink, green, paper = "#16373a", "#00675d", "#faf9f4"
    for index, pos in enumerate(starts):
        end = events[starts[index+1]][0] if index+1<len(starts) else header["duration"]
        durations.append(round((end-events[pos][0])*100)*10)
        lines = events[pos][2].splitlines()
        answer = events[pos+1][2].strip().splitlines()
        bg = Image.new("RGB", (1100,640), paper)
        d = ImageDraw.Draw(bg)

        def text(x,y,value,size=23,face="arial",color=ink,width=1010):
            font = ImageFont.truetype(face+".ttf",size)
            while font.getlength(value)>width and size>14:
                size -= 1
                font = ImageFont.truetype(face+".ttf",size)
            if font.getlength(value)>width:
                raise ValueError(value)
            d.text((x,y),value,font=font,fill=color,anchor="lt")

        d.rectangle((0,0,1100,69),fill=ink)
        text(38,25,"ПРОДОЛЖЕНИЕ СЛЕДУЕТ     /     ЛР 13",18,"arialbd",paper)
        text(900,24,"ШАГ    "+lines[2][:7],20,"arialbd","#fad484",185)
        text(38,101,lines[2][10:],38,"georgiab")
        d.rounded_rectangle((36,163,1064,248),8,fill="#e1eee7")
        text(54,179,lines[3],22,"consolab",green)
        if len(lines)>4:
            text(54,212,lines[4],21,"consola",ink,990)
        col = "#9c421f" if "error" in answer[0] or "fallback" in answer[0] else green
        text(38,275,answer[0],26,"consolab",col)
        for n,line in enumerate(answer[1:]):
            strong = line.startswith(("В отборе:", "В выдаче:", "N003 →"))
            text(38,322+31*n,line,22,"arialbd" if strong else "arial",green if strong else ink)
        for n in range(11):
            d.rectangle((38+94*n,610,121+94*n,616),fill=green if n<=index else "#d2ded9")
        frames.append(bg)
    frames[0].save(folder/"walkthrough.gif",save_all=True,append_images=frames[1:],
                   duration=durations,loop=0,disposal=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path(__file__).parent/"results")
    render(parser.parse_args().folder)
