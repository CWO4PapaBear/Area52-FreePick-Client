import hashlib,json,struct,sys
from pathlib import Path
d=json.loads(Path(__file__).with_name('spell-fields.json').read_bytes())
b=bytearray(Path(sys.argv[1]).read_bytes())
if hashlib.sha256(b).hexdigest()!=d['before']:raise ValueError('Unexpected input')
n,w,z,t=struct.unpack_from('<4I',b,4)
end=20+n*z
rows={struct.unpack_from('<I',b,i)[0]:i for i in range(20,end,z)}
for entry,j,v,text in sorted(d['changes'],key=lambda row:row[2]):
    if text is not None:
        if len(b)!=end+v:raise ValueError('Unexpected string offset')
        b.extend(text.encode()+bytes(1))
    struct.pack_into('<I',b,rows[entry]+4*j,v)
struct.pack_into('<I',b,16,len(b)-end)
if hashlib.sha256(b).hexdigest()!=d['after']:raise ValueError('Result mismatch')
with Path(sys.argv[2]).open('xb') as out:out.write(b)
