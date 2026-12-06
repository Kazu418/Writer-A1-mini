"""Registered handwritten variants with deterministic per-occurrence selection."""
from collections import Counter
from hashlib import sha256
from importlib.resources import files
import gzip
import json
import math
import random
import unicodedata

from .fonts import SUBSCRIPT, SUPERSCRIPT, _standard_glyph_paths, use_standard_font
from .geometry import flatten
from .model import PlotNoteError

FORMAT = 'plotnote-stroke-library-v1'
SMALL_KANA = set('ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶ')


def label_key(char):
    char = unicodedata.normalize('NFC', char)
    if len(char) == 1 and 0xFF01 <= ord(char) <= 0xFF5E:
        return chr(ord(char) - 0xFEE0)
    return char


def bounds(paths):
    xs, ys = zip(*(point for path in paths for point in path))
    return min(xs), min(ys), max(xs), max(ys)


def normalize(char, paths):
    """Fit ink to an em without stretching axes or resampling the trajectories."""
    if not paths or any(not path or any(len(p) != 2 or not all(math.isfinite(v) for v in p)
                                       for p in path) for path in paths):
        raise ValueError(f'Invalid stroke geometry for {char!r}')
    a,b,c,d = bounds(paths)
    w,h=c-a,d-b
    if not max(w,h):
        return [[[.50,.69 if char in '。．.、,' else .45]]]
    width,height,cx,cy=.86,.76,.50,.43
    if char in '。．.、,':
        width,height,cx,cy=.16,.20,.22,.70
    elif char=='・':
        width,height,cx,cy=.085,.085,.50,.44
    elif char in '「」':
        width,height,cx,cy=.50,.57,.53 if char=='「' else .47,.37 if char=='「' else .54
    elif char in SMALL_KANA:
        width,height,cx,cy=.59,.57,.50,.56
    elif char in 'ー−-–—=≈≃≡':
        width,height,cy=.78,.32,.43
    elif char in '_＿':
        width,height,cy=.76,.12,.75
    elif char.isascii() and char.isalnum():
        width=.83
        height=.48 if char in 'acemnorsuvwxz' else .70
        cy=(.91 if char in 'gjpqy' else .78)-height/2
    elif unicodedata.category(char)[0] in 'PS':
        width,height=.72,.73
        if char in '′″\'"`^':
            height,cy=.33,.23
    scale=min(width/w if w else math.inf,height/h if h else math.inf)
    return [[[round(cx+(x-(a+c)/2)*scale,6),round(cy+(y-(b+d)/2)*scale,6)]
             for x,y in path] for path in paths]


class StrokeLibrary:
    def __init__(self, path=None, seed=0):
        source = path if path is not None else files('plotnote').joinpath('data', 'writer-strokes.json.gz')
        payload = source.read_bytes()
        if source.name.endswith('.gz'):
            payload = gzip.decompress(payload)
        data=json.loads(payload)
        if data['format']!=FORMAT:
            raise ValueError('Unknown stroke library')
        self.primary=data['primary']
        self.personal=data['personal_fallback']
        self.bundled_legacy = path is None
        self.math=data.get('math',{})
        self.random=random.Random(seed)
        self.previous={}
        self.uses=Counter()
        self.standard=Counter()
        self.legacy=Counter()

    def legacy_variants(self, key):
        if self.bundled_legacy:
            self.bundled_legacy=False
            directory=files('plotnote').joinpath('data')
            for index in range(1,4):
                shard=directory.joinpath(f'writer-legacy-{index}.json.gz')
                self.personal.update(json.loads(gzip.decompress(shard.read_bytes())))
        return self.personal.get(key)

    def pick(self,char,*,math_context=False):
        key=label_key(char)
        preferred=self.math.get(key) if math_context else None
        entries=preferred or self.primary.get(key)
        if entries and (unicodedata.category(key)[0] in 'PS' or key in '々〃'):
            current = [entry for entry in entries if entry['source']=='ipad-followup']
            entries = current or entries
        previous_key=(key,bool(preferred))
        if entries:
            prev=self.previous.get(previous_key)
            if len(entries)>1 and prev is not None:
                index=self.random.randrange(len(entries)-1)
                index+=index>=prev
            else:
                index=self.random.randrange(len(entries))
            self.previous[previous_key]=index
            entry=entries[index]
            self.uses[entry['source']]+=1
            if key == '・':
                a,b,c,d=bounds(entry['paths'])
                x,y=(a+c)/2,(b+d)/2
                start_x,start_y=entry['paths'][0][0]
                # Use the approach of the recorded pen and stop at its ink center.
                # Plotting the remaining motion would retrace the same small spot.
                dx,dy=(start_x-x)*.67,(start_y-y)*.67
                if math.hypot(dx,dy)<.007:
                    return [[[x-.004,y+.003],[x+.004,y-.003]]],entry['source']
                return [[[x+dx,y+dy],[x,y]]],entry['source']
            return entry['paths'],entry['source']
        alternates={'-':'−','"':'″','っ':'つ','ょ':'よ','。':'0','·':'.'}
        if char in alternates and alternates[char] in self.primary:
            paths,source=self.pick(alternates[char])
            self.uses[source]-=1
            self.uses['derived-handwriting']+=1
            fitted=normalize('.' if char=='·' else char,paths)
            if char=='·':
                fitted=[[(x+.28,y-.25) for x,y in trail] for trail in fitted]
            return fitted,'derived-handwriting'
        if char in SUPERSCRIPT or char in SUBSCRIPT:
            base=(SUPERSCRIPT if char in SUPERSCRIPT else SUBSCRIPT)[char]
            if base in self.primary:
                paths,source=self.pick(base)
                self.uses[source]-=1
                self.uses['derived-handwriting']+=1
                dy=.01 if char in SUPERSCRIPT else .47
                return [[(.2+.58*x,dy+.58*y) for x,y in trail] for trail in paths],'derived-handwriting'
        if char in '①②':
            base=str(ord(char)-ord('①')+1)
            if base in self.primary:
                paths,source=self.pick(base)
                self.uses[source]-=1
                self.uses['derived-handwriting']+=1
                digit=[[(.24+.52*x,.18+.52*y) for x,y in trail] for trail in paths]
                return flatten('M.5 .07 C.98 .07 .98 .83 .5 .83 C.02 .83 .02 .07 .5 .07',
                               tolerance=.003)+digit,'derived-handwriting'
        explicit={
            '〜':'M.10 .45Q.30 .23 .50 .45T.90 .45',
            '・':'M.485 .44H.515',
            '「':'M.68 .13H.32V.69',
            '」':'M.32 .76H.68V.20',
            '‖':'M.37 .12V.80 M.63 .12V.80',
            '✓':'M.18 .51L.40 .74L.82 .20',
        }
        if char in explicit:
            self.uses['constructed-symbol']+=1
            return flatten(explicit[char],tolerance=.003),'constructed-symbol'
        try:
            with use_standard_font():
                paths=_standard_glyph_paths(char)
        except PlotNoteError:
            paths=[]
        if paths:
            self.standard[char]+=1
            self.uses['standard']+=1
            return normalize(char,paths),'standard'
        entries=self.legacy_variants(key)
        if entries:
            self.legacy[char]+=1
            self.uses['legacy-ink']+=1
            # This fallback never competes with the normal handwritten pool.
            return entries[self.random.randrange(len(entries))]['paths'],'legacy-ink'
        raise PlotNoteError(f'No available stroke glyph for {char!r}')


def fingerprint(paths):
    return sha256(json.dumps(paths,separators=(',',':')).encode()).hexdigest()
