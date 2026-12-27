#!/usr/bin/env python3
"""Count object references by type in specific exterior CELLs, across ESM3 files.

Answers "what is this cell made of" (actors vs statics vs activators/containers/etc),
which correlates with where OpenMW's per-cell memory goes.
"""
import struct, sys

# record types that define an object (their NAME subrecord is the object id)
OBJECT_TYPES = {
    b'NPC_': 'npc', b'CREA': 'creature', b'LEVC': 'creature(leveled)',
    b'LEVI': 'item(leveled)',
    b'STAT': 'static', b'ACTI': 'activator', b'CONT': 'container', b'DOOR': 'door',
    b'LIGH': 'light', b'MISC': 'misc', b'WEAP': 'weapon', b'ARMO': 'armor',
    b'CLOT': 'clothing', b'BOOK': 'book', b'INGR': 'ingredient', b'ALCH': 'apparatus',
    b'APPA': 'apparatus', b'LOCK': 'lockpick', b'PROB': 'probe', b'REPA': 'repair',
    b'BODY': 'bodypart', b'SOUN': 'sound', b'SNDG': 'soundgen',
}

# grid cells of interest: name -> (x, y)
TARGET = {
    'Old Ebonheart (7,-19)': (7, -19),
    'Old Ebonheart (6,-19)': (6, -19),
    'Ebon Tower (6,-18)': (6, -18),
    'Old Ebonheart Docks (7,-18)': (7, -18),
}

def subrecords(rec):
    j = 0
    while j + 8 <= len(rec):
        stype = rec[j:j+4]
        ssize = struct.unpack("<I", rec[j+4:j+8])[0]
        yield stype, rec[j+8:j+8+ssize]
        j += 8 + ssize

def build_id_map(paths):
    m = {}
    for path in paths:
        d = open(path, 'rb').read()
        n = len(d)
        hsize = struct.unpack("<I", d[4:8])[0]
        i = 16 + hsize
        while i + 16 <= n:
            rectype = d[i:i+4]
            rsize = struct.unpack("<I", d[i+4:i+8])[0]
            if rectype in OBJECT_TYPES:
                rec = d[i+16:i+16+rsize]
                for stype, sdata in subrecords(rec):
                    if stype == b'NAME':
                        m[sdata.split(b'\x00')[0]] = OBJECT_TYPES[rectype]
                        break
            i += 16 + rsize
    return m

def count_refs(path, id_map, target):
    # target: dict name -> (x, y); returns dict name -> dict category -> count
    want = {v: k for k, v in target.items()}  # (x,y) -> name
    counts = {name: {} for name in target}
    d = open(path, 'rb').read()
    n = len(d)
    hsize = struct.unpack("<I", d[4:8])[0]
    i = 16 + hsize
    while i + 16 <= n:
        rectype = d[i:i+4]
        rsize = struct.unpack("<I", d[i+4:i+8])[0]
        if rectype == b'CELL':
            rec = d[i+16:i+16+rsize]
            grid = None
            sub = list(subrecords(rec))
            # find grid from DATA, then count FRMR refs
            for stype, sdata in sub:
                if stype == b'DATA' and grid is None and len(sdata) >= 12:
                    flags = struct.unpack("<I", sdata[0:4])[0]
                    if (flags & 1) == 0:
                        gx = struct.unpack("<i", sdata[4:8])[0]
                        gy = struct.unpack("<i", sdata[8:12])[0]
                        grid = (gx, gy)
            if grid in want:
                name = want[grid]
                # resolve each FRMR -> next NAME
                for k in range(len(sub)):
                    if sub[k][0] == b'FRMR' and k + 1 < len(sub) and sub[k+1][0] == b'NAME':
                        oid = sub[k+1][1].split(b'\x00')[0]
                        cat = id_map.get(oid, 'unknown/other')
                        counts[name][cat] = counts[name].get(cat, 0) + 1
        i += 16 + rsize
    return counts

def main():
    files = sys.argv[1:]
    if not files:
        print("usage: count_refs.py <esm files...>")
        return
    id_map = build_id_map(files)
    print(f"built object-id map: {len(id_map)} ids")
    total = {name: 0 for name in TARGET}
    agg = {}
    for f in files:
        counts = count_refs(f, id_map, TARGET)
        for name, cats in counts.items():
            total[name] += sum(cats.values())
            for c, n in cats.items():
                agg[(name, c)] = agg.get((name, c), 0) + n
    # summary
    categories = ['npc', 'creature', 'creature(leveled)', 'static', 'activator',
                  'container', 'door', 'light', 'misc', 'weapon', 'armor', 'clothing',
                  'book', 'ingredient', 'apparatus', 'lockpick', 'probe', 'repair',
                  'bodypart', 'sound', 'soundgen', 'item(leveled)', 'unknown/other']
    for name in TARGET:
        row = [(c, agg.get((name, c), 0)) for c in categories if agg.get((name, c), 0)]
        row.sort(key=lambda x: -x[1])
        actors = sum(agg.get((name, c), 0) for c in ['npc', 'creature', 'creature(leveled)'])
        statics = agg.get((name, 'static'), 0)
        t = total[name]
        print(f"\n== {name} (total refs {t}) ==")
        for c, n in row:
            print(f"   {c:18s} {n}")
        print(f"   -> actors={actors}  statics={statics}")

if __name__ == '__main__':
    main()
