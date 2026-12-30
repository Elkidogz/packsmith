"""Byte-exact NBT reader/writer, stdlib only.

Round-trips a file unchanged, which matters because this tool reads structure
.nbt files and level.dat and must never corrupt one it only meant to inspect.
"""
import gzip, struct
# ---- typed wrappers so we can round-trip exactly ----
class Byte(int): pass
class Short(int): pass
class Int(int): pass
class Long(int): pass
class Float(float): pass
class Double(float): pass
class ByteArray(list): pass
class IntArray(list): pass
class LongArray(list): pass
class List(list):
    def __init__(s, it=(), et=None): super().__init__(it); s.et=et

# NBT strings are Java's MODIFIED UTF-8, not UTF-8. Two differences bite:
# a NUL is written as C0 80, and a character above U+FFFF is written as a
# surrogate PAIR of three-byte sequences (CESU-8) rather than one four-byte
# sequence. Python's utf-8 codec rejects both. One emoji on a sign inside one
# piece was enough to abort a whole simulation with a decode error pointing at
# a byte offset — which tells the reader nothing about which pack is at fault.
def mutf8_decode(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    units = []
    i, n = 0, len(raw)
    while i < n:
        b = raw[i]
        if b < 0x80:
            units.append(b); i += 1
        elif b & 0xE0 == 0xC0 and i + 1 < n:
            units.append(((b & 0x1F) << 6) | (raw[i+1] & 0x3F)); i += 2
        elif b & 0xF0 == 0xE0 and i + 2 < n:
            units.append(((b & 0x0F) << 12) | ((raw[i+1] & 0x3F) << 6)
                         | (raw[i+2] & 0x3F)); i += 3
        else:
            # Not decodable as modified UTF-8 either. Keep going with a
            # replacement rather than losing the rest of the file: this is an
            # inspection tool, and one bad name should cost one name.
            units.append(0xFFFD); i += 1
    out = []
    j = 0
    while j < len(units):
        u = units[j]
        if 0xD800 <= u <= 0xDBFF and j + 1 < len(units) \
                and 0xDC00 <= units[j+1] <= 0xDFFF:
            out.append(chr(0x10000 + ((u - 0xD800) << 10) + (units[j+1] - 0xDC00)))
            j += 2
        else:
            out.append(chr(u) if not 0xD800 <= u <= 0xDFFF else "�")
            j += 1
    return "".join(out)


def mutf8_encode(text):
    """Bytes for an NBT string. Plain UTF-8 unless the string needs the
    modified form, so an ordinary name round-trips byte for byte."""
    if "\x00" not in text and all(ord(c) <= 0xFFFF for c in text):
        return text.encode("utf-8")
    out = bytearray()
    for ch in text:
        cp = ord(ch)
        if cp == 0:
            out += b"\xc0\x80"
        elif cp <= 0x7F:
            out.append(cp)
        elif cp <= 0x7FF:
            out += bytes((0xC0 | (cp >> 6), 0x80 | (cp & 0x3F)))
        elif cp <= 0xFFFF:
            out += bytes((0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F),
                          0x80 | (cp & 0x3F)))
        else:
            cp -= 0x10000
            for half in (0xD800 + (cp >> 10), 0xDC00 + (cp & 0x3FF)):
                out += bytes((0xE0 | (half >> 12), 0x80 | ((half >> 6) & 0x3F),
                              0x80 | (half & 0x3F)))
    return bytes(out)


class R:
    def __init__(s,d): s.d=d; s.i=0
    def u1(s): v=s.d[s.i]; s.i+=1; return v
    def st(s):
        n=struct.unpack_from('>H',s.d,s.i)[0]; s.i+=2
        v=mutf8_decode(s.d[s.i:s.i+n]); s.i+=n; return v
def rd(r,t):
    if t==1: v=struct.unpack_from('>b',r.d,r.i)[0]; r.i+=1; return Byte(v)
    if t==2: v=struct.unpack_from('>h',r.d,r.i)[0]; r.i+=2; return Short(v)
    if t==3: v=struct.unpack_from('>i',r.d,r.i)[0]; r.i+=4; return Int(v)
    if t==4: v=struct.unpack_from('>q',r.d,r.i)[0]; r.i+=8; return Long(v)
    if t==5: v=struct.unpack_from('>f',r.d,r.i)[0]; r.i+=4; return Float(v)
    if t==6: v=struct.unpack_from('>d',r.d,r.i)[0]; r.i+=8; return Double(v)
    if t==7:
        n=struct.unpack_from('>i',r.d,r.i)[0]; r.i+=4
        v=ByteArray(struct.unpack_from('>%db'%n,r.d,r.i)); r.i+=n; return v
    if t==8: return r.st()
    if t==9:
        et=r.u1(); n=struct.unpack_from('>i',r.d,r.i)[0]; r.i+=4
        return List([rd(r,et) for _ in range(n)], et)
    if t==10:
        o={}
        while True:
            tt=r.u1()
            if tt==0: return o
            k=r.st(); o[k]=rd(r,tt)
    if t==11:
        n=struct.unpack_from('>i',r.d,r.i)[0]; r.i+=4
        v=IntArray(struct.unpack_from('>%di'%n,r.d,r.i)); r.i+=4*n; return v
    if t==12:
        n=struct.unpack_from('>i',r.d,r.i)[0]; r.i+=4
        v=LongArray(struct.unpack_from('>%dq'%n,r.d,r.i)); r.i+=8*n; return v
    raise ValueError(t)

def tid(v):
    if isinstance(v,Byte): return 1
    if isinstance(v,Short): return 2
    if isinstance(v,Int): return 3
    if isinstance(v,Long): return 4
    if isinstance(v,Float): return 5
    if isinstance(v,Double): return 6
    if isinstance(v,ByteArray): return 7
    if isinstance(v,str): return 8
    if isinstance(v,List): return 9
    if isinstance(v,dict): return 10
    if isinstance(v,IntArray): return 11
    if isinstance(v,LongArray): return 12
    if isinstance(v,bool): return 1
    if isinstance(v,int): return 3
    if isinstance(v,float): return 6
    if isinstance(v,list): return 9
    raise ValueError(type(v))
def wstr(o,s):
    b=mutf8_encode(s); o.extend(struct.pack('>H',len(b))); o.extend(b)
def wr(o,v):
    t=tid(v)
    if t==1: o.extend(struct.pack('>b',int(v)))
    elif t==2: o.extend(struct.pack('>h',int(v)))
    elif t==3: o.extend(struct.pack('>i',int(v)))
    elif t==4: o.extend(struct.pack('>q',int(v)))
    elif t==5: o.extend(struct.pack('>f',float(v)))
    elif t==6: o.extend(struct.pack('>d',float(v)))
    elif t==7: o.extend(struct.pack('>i',len(v))); o.extend(struct.pack('>%db'%len(v),*v))
    elif t==8: wstr(o,v)
    elif t==9:
        # A list read from disk carries the element type it was STORED with. If it was
        # stored empty that type is 0 (TAG_End), and appending to it later would write
        # type 0 with a non-zero count - a file that no reader can parse. The contents
        # are authoritative whenever there are any, so they win over the stored type.
        et=tid(v[0]) if len(v) else (getattr(v,'et',None) or 0)
        o.append(et); o.extend(struct.pack('>i',len(v)))
        for e in v: wr(o,e)
    elif t==10:
        for k,val in v.items():
            o.append(tid(val)); wstr(o,k); wr(o,val)
        o.append(0)
    elif t==11: o.extend(struct.pack('>i',len(v))); o.extend(struct.pack('>%di'%len(v),*v))
    elif t==12: o.extend(struct.pack('>i',len(v))); o.extend(struct.pack('>%dq'%len(v),*v))

def load(src):
    """Read NBT from a path, a bytes object, or any file-like with .read()."""
    if isinstance(src, (bytes, bytearray)):
        raw = bytes(src)
    elif hasattr(src, 'read'):
        raw = src.read()
    else:
        raw = open(src, 'rb').read()
    gz = raw[:2]==b'\x1f\x8b'
    if gz: raw=gzip.decompress(raw)
    r=R(raw); t=r.u1(); name=r.st()
    return rd(r,t), name, gz
def save(path, root, name='', gz=True):
    o=bytearray(); o.append(10); wstr(o,name); wr(o,root)
    data=bytes(o)
    if gz: data=gzip.compress(data, mtime=0)
    open(path,'wb').write(data)
