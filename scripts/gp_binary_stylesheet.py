#!/usr/bin/env python
"""Read or patch the binary key-value stylesheet (Content/BinaryStylesheet) inside a .gp container.

Usage:
  python -I gp_binary_stylesheet.py song.gp --get KEY [--get KEY ...]
  python -I gp_binary_stylesheet.py song.gp --list [--filter SUBSTR]
  python -I gp_binary_stylesheet.py song.gp --set KEY=VALUE [...] [-o out.gp]
      [--drop-gp8-stylesheets]

BinaryStylesheet format (GP6/7/8; GP8 still writes it alongside its own protobuf Stylesheets/):
  4-byte big-endian entry count, then per entry:
    keyLen (1 byte), key (UTF-8), type (1 byte), value:
    0 bool (1 byte), 1 int32 (BE), 2 float32 (BE), 3 string (2-byte BE length + UTF-8),
    4/5 two-float point (8 bytes), 6 rect/bounds (16 bytes), 7 RGBA colour (4 bytes).
  Opaque types are kept byte-for-byte when rewriting.

Track-name orientation lives here, not in GPIF <ShortName>:
  System/horizontalTrackNameOnFirstSystem, System/horizontalTrackNameOnOtherSystems
  false -> track name / short name drawn vertically with Global/Font/VerticalTrackName
  true  -> horizontally with Global/Font/HorizontalTrackName
GP8 additionally stores its own stylesheet copy in Content/Stylesheets/score.gpss (protobuf, not keyed
by name). --drop-gp8-stylesheets removes Content/Stylesheets/ and Content/ScoreViews/ from the output
so GP8 falls back to BinaryStylesheet the way it does for a GP7 container.
"""
import struct
import sys
import zipfile

BS = 'Content/BinaryStylesheet'
OPAQUE = {4: 8, 5: 8, 6: 16, 7: 4}


def parse(raw):
    count = struct.unpack('>I', raw[:4])[0]
    i = 4
    entries = []
    for _ in range(count):
        klen = raw[i]; i += 1
        key = raw[i:i + klen].decode('utf-8'); i += klen
        t = raw[i]; i += 1
        if t == 0:
            entries.append([key, t, raw[i]]); i += 1
        elif t == 1:
            entries.append([key, t, struct.unpack('>i', raw[i:i + 4])[0]]); i += 4
        elif t == 2:
            entries.append([key, t, struct.unpack('>f', raw[i:i + 4])[0]]); i += 4
        elif t == 3:
            n = struct.unpack('>H', raw[i:i + 2])[0]; i += 2
            entries.append([key, t, raw[i:i + n].decode('utf-8')]); i += n
        elif t in OPAQUE:
            n = OPAQUE[t]
            entries.append([key, t, raw[i:i + n].hex()]); i += n
        else:
            raise ValueError(f'unknown BinaryStylesheet value type {t} for key {key!r}')
    if i != len(raw):
        raise ValueError(f'BinaryStylesheet: parsed {i} of {len(raw)} bytes')
    return entries


def serialize(entries):
    out = bytearray(struct.pack('>I', len(entries)))
    for key, t, v in entries:
        kb = key.encode('utf-8')
        out += bytes([len(kb)]) + kb + bytes([t])
        if t == 0:
            out.append(1 if v else 0)
        elif t == 1:
            out += struct.pack('>i', int(v))
        elif t == 2:
            out += struct.pack('>f', float(v))
        elif t == 3:
            vb = str(v).encode('utf-8')
            out += struct.pack('>H', len(vb)) + vb
        else:
            out += bytes.fromhex(v)
    return bytes(out)


def coerce(t, text):
    if t == 0:
        low = text.strip().lower()
        if low in ('1', 'true', 'yes', 'on'):
            return 1
        if low in ('0', 'false', 'no', 'off'):
            return 0
        raise ValueError(f'bool expects true/false, got {text!r}')
    if t == 1:
        return int(text)
    if t == 2:
        return float(text)
    if t == 3:
        return text
    raise ValueError('opaque BinaryStylesheet values can only be read, not set')


def read_gp(path):
    with zipfile.ZipFile(path) as z:
        return z.read(BS)


def write_gp(src, dst, bs_bytes, drop_gp8):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if drop_gp8 and (info.filename.startswith('Content/Stylesheets/') or info.filename.startswith('Content/ScoreViews/')):
                continue
            data = bs_bytes if info.filename == BS else zin.read(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = zipfile.ZIP_STORED if info.is_dir() else zipfile.ZIP_DEFLATED
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)


def main(argv):
    if len(argv) < 2:
        print(__doc__); return 2
    src = argv[0]
    args = argv[1:]
    out = None
    listing = False
    filt = None
    gets, sets = [], []
    drop = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--list': listing = True
        elif a == '--filter': filt = args[i + 1]; i += 1
        elif a == '--get': gets.append(args[i + 1]); i += 1
        elif a == '--set': sets.append(args[i + 1]); i += 1
        elif a == '-o': out = args[i + 1]; i += 1
        elif a == '--drop-gp8-stylesheets': drop = True
        else: raise SystemExit(f'unknown argument {a}')
        i += 1
    entries = parse(read_gp(src))
    if listing:
        for key, t, v in entries:
            if filt is None or filt in key:
                print(f'{key} = {v}')
        return 0
    for key in gets:
        hit = [v for k, t, v in entries if k == key]
        print(f'{key} = {hit[0] if hit else "<missing>"}')
    patched = False
    for spec in sets:
        key, _, val = spec.partition('=')
        hit = [e for e in entries if e[0] == key]
        if not hit:
            raise SystemExit(f'{key}: key not found (only existing keys can be set)')
        hit[0][2] = coerce(hit[0][1], val)
        patched = True
    if out:
        raw = serialize(entries) if patched else read_gp(src)
        write_gp(src, out, raw, drop)
        print(f'wrote {out}')
    elif patched:
        raise SystemExit('--set needs -o out.gp')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
