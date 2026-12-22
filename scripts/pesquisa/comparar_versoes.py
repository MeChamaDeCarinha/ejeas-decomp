import sys,struct,re,hashlib
P=sys.argv[1]
def st(b): return set(m.decode() for m in re.findall(rb'[\x20-\x7e]{5,}',b))
a=open(P+'/p9_170.bin','rb').read();b=open(P+'/p9_140.bin','rb').read()
sa,sb=st(a),st(b)
skip=re.compile(r'^\s*(A2DP|A2dp|AGHFP|EVENT_)')
f=lambda s: re.search(r'[A-Za-z]{4,}',s) and not skip.match(s)
n17=sorted(filter(f,sa-sb)); n14=sorted(filter(f,sb-sa))
print('### ONLY 1.7 from "E"',len(n17)); print('\n'.join(s[:150] for s in n17 if s.strip()>='DVR'))
print('\n### ONLY 1.4 from "E"',len(n14)); print('\n'.join(s[:150] for s in n14 if s.strip()>='Ev'))
def fs(p):
    d=open(p,'rb').read(); n=struct.unpack('<H',d[8:10])[0]; r={}
    for i in range(n):
        x,o,l=struct.unpack('<III',d[12+12*i:24+12*i])
        no=x&0x7fffffff; 
        if x>>31 or no>=len(d): continue
        nl=struct.unpack('<H',d[no:no+2])[0]; name=d[no+2:no+2+nl].decode('latin1')
        r.setdefault(name,d[o:o+l])
    return r
A,C=fs(P+'/p7_170.bin'),fs(P+'/p7_140.bin')
print('\n### files')
for k in sorted(set(A)|set(C)):
    x,y=A.get(k),C.get(k); print(k,x and len(x),y and len(y),'same' if x==y else 'DIFF')
print('\n### keywords count 1.7 / 1.4')
for w in ('Ejeas','GAIA','EUC','BUTTON_','Mesh','MESH','FM','DVR','TWS','LED','Mic','EQ','Language','V6 Pro','PRO+','Siri','Batt'):
    print(w,a.count(w.encode()),b.count(w.encode()))
