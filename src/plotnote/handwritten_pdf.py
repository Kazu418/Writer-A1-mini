"""Replace selectable PDF text with registered stroke glyphs and preserve graphics."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import random
import re

import fitz

from .handoff import CONTRACT
from .model import PlotNoteError
from .stroke_library import StrokeLibrary, bounds

BOX={'─':'LR','│':'UD','┌':'RD','┐':'LD','└':'RU','┘':'LU','┬':'LRD','┴':'LRU','├':'UDR'}


def box_strokes(char, left, width, base, size):
    middle=(left+.5*width,base-.34*size)
    endpoints={'L':(left,middle[1]),'R':(left+width,middle[1]),
               'U':(middle[0],base-.9*size),'D':(middle[0],base+.22*size)}
    return [[middle,endpoints[direction]] for direction in BOX[char]]


def technical_line(chars):
    text=''.join(ch['c'] for _,ch in chars)
    return (any(c in BOX for c in text) or
            sum(c in '=¬⊕⊗∑√^<>≤≥' for c in text)>=2 or
            any('mono' in span.get('font','').lower() for span,_ in chars))


def offset_char(entry, dx, dy):
    span,ch=entry
    x,y=ch['origin']
    a,b,c,d=ch['bbox']
    return span,{**ch,'origin':(x+dx,y+dy),'bbox':(a+dx,b+dy,c+dx,d+dy)}


def paragraph_lines(block, rng, edges):
    lines=[[(span,ch) for span in line['spans'] for ch in span['chars']]
           for line in block['lines']]
    changed=0
    if any(tuple(line['dir'])!=(1.,0.) for line in block['lines']):
        raise ValueError('Unsupported writing direction')
    for index in range(len(lines)-1):
        # Use only existing continuation lines in the same text block.
        head,tail=lines[index],lines[index+1]
        if not head or not tail or technical_line(head) or technical_line(tail):
            continue
        em=head[-1][0]['size']
        if abs(tail[0][0]['size']-em)>.08*em:
            continue
        if not .6*em < tail[0][1]['origin'][1]-head[-1][1]['origin'][1] < 1.75*em:
            continue
        left=tail[0][1]['bbox'][0]
        if abs(head[0][1]['bbox'][0]-left) > 1.5*em:
            continue
        candidates=[]
        for count in range(1,min(len(head)-5,8)+1):
            staying,moved=head[:-count],head[-count:]
            before,after=staying[-1][1]['c'],moved[0][1]['c']
            if after in '、。，．？！）」』】〉》］ぁぃぅぇぉっゃゅょァィゥェォッャュョー' or before in '（「『【〈《［':
                continue
            if before.isascii() and after.isascii() and before.isalnum() and after.isalnum():
                continue
            if after.isspace():
                continue
            lead=moved[0][1]['bbox'][0]
            width=moved[-1][1]['bbox'][2]-lead
            if tail[-1][1]['bbox'][2]+width > edges[1]-em*.35:
                continue
            candidates.append((count,width))
        if not candidates:
            continue
        if len(tail)<=3:
            count,width=min(candidates,key=lambda v:(
                not head[-v[0]-1][1]['c'].isspace(),abs(v[0]+len(tail)-7)))
        else:
            desired=rng.choice((2,3,4))
            count,width=min(candidates,key=lambda v:abs(v[0]-desired))
        moved=head[-count:]
        dx=left-moved[0][1]['bbox'][0]
        dy=tail[0][1]['origin'][1]-moved[0][1]['origin'][1]
        lines[index]=head[:-count]
        lines[index+1]=[offset_char(entry,dx,dy) for entry in moved]+[
            offset_char(entry,width,0) for entry in tail]
        changed+=1
    return lines,changed


def replacements(page,library,rng,reflow):
    blocks=page.get_text('rawdict')['blocks']
    if any(block['type']!=0 for block in blocks):
        raise ValueError(f'Page {page.number+1}: contains raster images')
    right=max((line['bbox'][2] for block in blocks for line in block['lines']),default=page.rect.x1)
    for block in blocks:
        if not block['lines']:
            continue
        lines,changed=paragraph_lines(block,rng,(page.rect.x0,min(page.rect.x1,right)))
        reflow['changed']+=changed
        paragraph_y=rng.uniform(-.11,.11)
        paragraph_x=rng.uniform(-.28,.28)
        paragraph_size=rng.uniform(.97,1.03)
        for line_index,chars in enumerate(lines):
            if not chars:
                continue
            text=''.join(ch['c'] for _,ch in chars)
            technical=technical_line(chars)
            dx=0 if technical else paragraph_x+rng.uniform(-.21,.21)+(.11 if line_index==0 else 0)
            dy=0 if technical else paragraph_y+rng.uniform(-.095,.095)
            line_size=1 if technical else paragraph_size*rng.uniform(.965,1.035)
            drift=0.
            word_size=1.
            word_start=True

            math_y={m.start() for m in re.finditer(r'(?<![A-Za-z])y(?![A-Za-z])',text)
                    if re.search(r'[=＋+−×÷≤≥<>^]|[XYxy]\(',text[max(0,m.start()-9):m.end()+9])}
            for index,(span,ch) in enumerate(chars):
                char=ch['c']
                if char.isspace():
                    word_start=True
                    continue
                left,_,right,_=ch['bbox']
                width=max(right-left,.05)
                _,baseline=ch['origin']
                size=span['size']
                if char in BOX:
                    placed=box_strokes(char,left,width,baseline,size)
                    source='diagram-rule'
                    library.uses[source]+=1
                else:
                    paths,source=library.pick(char,math_context=index in math_y)
                    a,b,c,d=bounds(paths)
                    span_width=c-a
                    # The optical center follows the original advance cell.
                    # A width cap prevents neighboring handwritten variants from touching.
                    if word_start or (not char.isascii() and index%5==0):
                        word_size=1 if technical else rng.uniform(.965,1.035)
                    word_start=char in '。！？.!?'
                    size_factor=1 if technical else line_size*word_size*rng.uniform(.965,1.035)
                    ink_width_limit=.88 if technical else .82
                    scale=min(size*size_factor,ink_width_limit*width/max(span_width,1e-8))
                    center=left+(right-left)*(.23 if char in '。、' else .50)
                    drift=.72*drift+rng.uniform(-.049,.049) if not technical else 0.
                    shift=dx*size+max(-.078*width,min(.078*width,drift*width))
                    wave=0 if technical else .053*size*math.sin((left-chars[0][1]['bbox'][0])/43)
                    lift=0 if technical else rng.uniform(-.018,.018)*size
                    placed=[[(center+shift+(x-(a+c)/2)*scale,
                              baseline+(y-.80)*size*size_factor+dy*size+wave+lift) for x,y in trail] for trail in paths]
                    # Uniformly reduce if the original advance is particularly narrow.
                    # The vertical center follows baseline and em size even when width is capped.
                    if scale<size*size_factor and span_width>0:
                        cy=baseline+((b+d)/2-.80)*size*size_factor+dy*size+wave+lift
                        placed=[[(x,cy+(y-cy)*(scale/(size*size_factor))) for x,y in trail] for trail in placed]
                if any(not (page.rect.x0<=x<=page.rect.x1 and page.rect.y0<=y<=page.rect.y1)
                       for trail in placed for x,y in trail):
                    raise ValueError(f'Page {page.number+1}: {char!r} extends outside the paper')
                yield char,source,placed,span['color'],min(.85,max(.36,size*.064))


def list_bullets(page):
    """Recognize small round vector markers immediately left of a text line."""
    lines=[line for block in page.get_text('rawdict')['blocks'] if block['type']==0
           for line in block['lines'] if line['spans']]
    for drawing in page.get_drawings():
        rect=drawing['rect']
        fill=drawing.get('fill')
        if (drawing['type']!='f' or not fill or max(fill)>.4 or not 1.8<=rect.width<=5.5
                or abs(rect.width-rect.height)>.12 or not 4<=len(drawing['items'])<=24
                or any(item[0]!='c' for item in drawing['items'])):
            continue
        center=(rect.y0+rect.y1)/2
        if any(line['bbox'][1]+.2*line['spans'][0]['size'] < center < line['bbox'][3]
               and .28*line['spans'][0]['size'] < line['bbox'][0]-rect.x1 < 1.5*line['spans'][0]['size']
               for line in lines):
            yield rect,fill


def open_pdf(source):
    try:
        document = fitz.open(source)
    except (OSError, RuntimeError, ValueError) as error:
        raise PlotNoteError(f"Cannot open PDF: {error}") from error
    if not document.is_pdf or document.needs_pass or not 0 < len(document) <= 200:
        document.close()
        raise PlotNoteError("Input must be an unencrypted PDF of 1 to 200 pages")
    return document


def render(source,target,library,seed):
    report=[]
    fixed=CONTRACT
    pt_per_mm=72/25.4
    width,height=fixed['tile_mm']
    x=fixed['a4_window_x_mm']
    allowed=[fitz.Rect(x*pt_per_mm,y*pt_per_mm,(x+width)*pt_per_mm,(y+height)*pt_per_mm)
             for y in fixed['a4_window_y_mm']]
    with open_pdf(source) as document:
        for page in document:
            if list(page.annots() or []) or list(page.widgets() or []):
                raise ValueError(f"Page {page.number+1}: annotations and form fields must be flattened first")
            graphics=len(page.get_drawings())
            bullets=list(list_bullets(page))
            for rect,_ in bullets:
                page.add_redact_annot(rect+(-.15,-.15,.15,.15),fill=False,cross_out=False)
            if bullets:
                page.apply_redactions(images=0,graphics=1,text=1)
                if len(page.get_drawings())!=graphics-len(bullets):
                    raise ValueError(f'Page {page.number+1}: bullet isolation changed other graphics')
            reflow=Counter()
            entries=list(replacements(page,library,random.Random(seed+page.number),reflow))
            page.add_redact_annot(page.rect,fill=False,cross_out=False)
            page.apply_redactions(images=0,graphics=0,text=0)
            if page.get_text().strip() or len(page.get_drawings())!=graphics-len(bullets):
                raise ValueError(f'Page {page.number+1}: text replacement changed original graphics')
            shape=page.new_shape()
            fallbacks=Counter()
            outside=0
            pen=.15*pt_per_mm
            for char,kind,paths,rgb,line_width in entries:
                color=tuple(((rgb>>shift)&255)/255 for shift in (16,8,0))
                a,b,c,d=bounds(paths)
                if not any(tile.contains(fitz.Rect(a-pen,b-pen,c+pen,d+pen)) for tile in allowed):
                    outside+=1
                if kind in ('standard','constructed-symbol','derived-handwriting','legacy-ink'):
                    fallbacks[(char,kind)]+=1
                for trail in paths:
                    if len(trail)==1:
                        vx,vy=trail[0]
                        trail=[(vx-.05,vy),(vx+.05,vy)]
                    shape.draw_polyline(trail)
                shape.finish(color=color,width=line_width,lineCap=1,lineJoin=1,closePath=False)
            mark_rng=random.Random(seed+10_000+page.number)
            for rect,color in bullets:
                paths,_=library.pick('・')
                a,b,c,d=bounds(paths)
                cx=(rect.x0+rect.x1)/2+mark_rng.uniform(-.30,.30)
                cy=(rect.y0+rect.y1)/2+mark_rng.uniform(-.32,.32)
                scale=mark_rng.uniform(.8,1.25)/max(c-a,d-b,.012)
                for trail in paths:
                    ink=[(cx+(x-(a+c)/2)*scale,cy+(y-(b+d)/2)*scale) for x,y in trail]
                    if len(ink)==1:
                        ink=[ink[0],(ink[0][0]+.1,ink[0][1])]
                    shape.draw_polyline(ink)
                shape.finish(color=color,width=mark_rng.uniform(1.0,1.35),lineCap=1,lineJoin=1,closePath=False)
            shape.commit()
            page.clean_contents(sanitize=True)
            report.append(dict(page=page.number+1,characters=len(entries),original_graphics=graphics,
                               outside_owner_window=outside, changed_line_breaks=reflow['changed'], handwritten_bullets=len(bullets), fallback=[
                                   dict(character=c,source=s,count=count) for (c,s),count in sorted(fallbacks.items())]))
        document.save(target,garbage=4,deflate=True)
    with fitz.open(target) as proof:
        if len(proof)!=len(report) or any(page.get_text().strip() or page.get_images() or page.get_fonts()
                                         for page in proof):
            raise ValueError('Vector proof verification failed')
    return dict(seed=seed,pages=report,uses=dict(library.uses),standard=dict(library.standard),legacy=dict(library.legacy))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('library',type=Path,nargs='?',help='省略すると同梱の公開字庫を使用')
    parser.add_argument('output',type=Path)
    parser.add_argument('--seed',type=int,default=12600)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    library=StrokeLibrary(args.library,args.seed)
    result=render(args.source,args.output/'stroke-preview.pdf',library,args.seed)
    (args.output/'font-usage.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='pages'},ensure_ascii=False))
    print('Pages',len(result['pages']),'outside-window glyphs',sum(x['outside_owner_window'] for x in result['pages']))


if __name__=='__main__':
    main()
