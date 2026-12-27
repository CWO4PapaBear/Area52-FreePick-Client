"""Transform a dict of archive members after applying wardrobe-ui.patch. Pass the server PR pet-audit.csv as input."""
import struct,csv
from pathlib import Path
from sys import argv
from struct import unpack_from
def head(b):
 m,n,w,s,t=struct.unpack_from('<4s4I',b)
 assert m==b'WDBC' and len(b)==20+n*s+t
 return n,w,s,t
def rows(b):
 n,w,s,t=head(b)
 return {struct.unpack_from('<I',b,i)[0]:b[i:i+s] for i in range(20,20+n*s,s)}
def get(n):
 global key,b,w,s,pool,rs
 key='DBFilesClient\\'+n+'.dbc';b=c[key];count,w,s,l=head(b);pool=b[20+count*s:];rs=rows(b);assert len(rs)==count
def add(name):
 global pool
 i=len(pool);pool+=name.encode()+b'\0';return i
def edit(r,**kw):
 v=bytearray(r)
 for n,x in kw.items():struct.pack_into('<I',v,4*int(n[1:]),x)
 return bytes(v)
def save():
 c[key]=struct.pack('<4s4I',b'WDBC',len(rs),w,s,len(pool))+b''.join(rs[i] for i in sorted(rs))+pool
 head(c[key])
def transform(catalog, audit):
 global c
 c=catalog
 pets={int(r[0]):r for r in list(csv.reader(open(audit,encoding='utf-8-sig')))[1:] if r[5]=='missing'}
 get('Creature');used={struct.unpack_from('<I',r,4)[0]:r for r in rs.values()};preview={}
 for i,(a,r) in enumerate(pets.items()):
  x=230000+i;assert x not in used
  j=max(rs)+1;rs[j]=edit(used[200099],f0=j,f1=x,f2=add(r[4]),f19=int(r[8]));preview[a]=x
 save()
 get('Appearances');assert struct.unpack_from('<I',rs.pop(180021),4)[0]==918854
 for a,x in preview.items():
  assert struct.unpack_from('<I',rs[a],4)[0]==int(pets[a][1])
  rs[a]=edit(rs[a],f3=x,f8=x)
 save()
 for n in ['Item','ItemAddon']:
  get(n);byid={struct.unpack_from('<I',r,0 if n=='Item' else 4)[0]:r for r in rs.values()}
  for a in (48264,50525):
   r=pets[a];x=int(r[1]);assert x not in byid
   if n=='Item':rs[x]=edit(rs[601739],f0=x)
   else:
    j=max(rs)+1;rs[j]=edit(byid[601739],f0=j,f1=x,f2=add('Elemental Lodestone: '+r[4]),f19=add('@Earth Elemental@'))
  save()
 return c
