import sys,struct,hashlib,re,os,difflib
def parts(p):
    d=open(p,'rb').read();o=0;r={}
    while o+12<=len(d):
        t=d[o:o+8];l=struct.unpack('>I',d[o+8:o+12])[0];b=d[o+12:o+12+l]
        if t==b'PARTDATA': r[struct.unpack('>I',b[:4])[0]]=b[4:]
        o+=12+l
    return r
A,B=parts(sys.argv[1]),parts(sys.argv[2])
for k in sorted(set(A)|set(B)):
    a,b=A.get(k,b''),B.get(k,b'')
    nd=sum(x!=y for x,y in zip(a,b))
    print('part',k,'1.7:',len(a),'1.4:',len(b),'IDENTICAL' if a==b else 'differ (%d same-offset byte diffs)'%nd)
out=sys.argv[3]
for n,P in(('170',A),('140',B)):
    for k,v in P.items(): open(f'{out}/p{k}_{n}.bin','wb').write(v)
def st(b): return [m.decode() for m in re.findall(rb'[\x20-\x7e]{6,}',b)]
for k in sorted(A):
    if A[k]==B.get(k): continue
    a,b=set(st(A[k])),set(st(B[k]))
    good=lambda s: re.search(r'[A-Za-z]{4,}',s) and (len(s)>=9)
    print('\n#### part',k,'only 1.7:',len(a-b),'only 1.4:',len(b-a))
    print('-- ONLY 1.7');[print('  ',s[:200]) for s in sorted(filter(good,a-b))[:120]]
    print('-- ONLY 1.4');[print('  ',s[:200]) for s in sorted(filter(good,b-a))[:120]]
