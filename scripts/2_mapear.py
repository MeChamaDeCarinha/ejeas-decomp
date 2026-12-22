import sys,re,struct,collections,bisect,json
P,O,v,ver=sys.argv[1:5]
d=open(f'{P}/p9_{v}.bin','rb').read(); h=struct.unpack('<%dH'%(len(d)//2),d[:len(d)//2*2]); C=min(m.start() for m in re.finditer(rb'(?:[\x20-\x7e\n]{8,}\x00){4}',d))//2
S={m.start():m.group()[:-1].decode() for m in re.finditer(rb'(?<=\x00)[\x20-\x7e\n\r\t]{3,}\x00',d) if m.start()>=C*2}
sx=lambda q:q-4096 if q&0x800 else q
call={};ld={}
for i in range(1,C-2):
    a,b,c=h[i:i+3]
    if a>>12==15 and b>>12==14 and h[i-1]>>12!=15 and (b>>5&7)==1 and b&1:
        t=i+(sx(a&0xfff)<<8)+((b>>1)&15|(b>>8&15)<<4)
        if 0<=t<C: call[i]=t
    if a==0xf780 and b>>12==15 and c>>14==1:
        p=b&0xfff; ld[i]=((p>>4)<<13|(c>>11&7)<<10|c&0x3ff,(p&15)-2)
    if a==0xf780 and b>>12==15 and c>>12==14 and (c>>4&15)==5: ld[i]=((b&0xfff)<<8|(c>>8&15)<<4|c&15,'ARG')
psh={i for i in range(1,C) if h[i]>>8 in(0x1c,0x1d) and h[i-1] in(0x4cd8,0)}
cnt=collections.Counter(call.values())
st=sorted(psh|{t for t,n in cnt.items() if n>=2 or t in psh}|{t for t in cnt if h[t-1]==0x4cd8})
fn=lambda i:st[bisect.bisect_right(st,i)-1]
hits={i:S[a] for i,(a,r) in ld.items() if a in S}
sr=collections.defaultdict(list);cs=collections.defaultdict(set);cr=collections.defaultdict(set)
for i,s in hits.items(): sr[fn(i)].append(s)
for i,t in call.items():
    if i>=st[0]: cs[fn(i)].add(t); cr[t].add(fn(i))
E=[a for a,r in ld.values() if r=='ARG'];print(ver,'e-form loads',len(E),'exact string starts',sum(a in S for a in E),'distinct',len({a for a in E if a in S}))
print(ver,'functions',len(st),'calls',len(call),'to known start %.1f%%'%(100*sum(t in set(st) for t in call.values())/len(call)),'const loads',len(ld),'string refs',len(hits),'distinct strings',len(set(hits.values())),'of',len(S),'functions with text',len(sr))
with open(f'{O}/mapa_{ver}.txt','w') as o:
    for a,b in zip(st,st[1:]+[C]):
        o.write(f"\nfunc_{a*2:06x}  tamanho={(b-a)*2}  chamada_por={','.join('func_%06x'%(x*2) for x in sorted(cr[a])[:12])}\n")
        for s in sr[a]: o.write(f"    texto: {s!r}\n")
        i=a;row=[]
        def fl():
            if row: o.write(f"  {row[0][0]*2:06x}: {' '.join('%04x'%w for _,w in row)}\n"); row.clear()
        while i<b:
            if i in call: fl(); o.write(f"  {i*2:06x}: {h[i]:04x} {h[i+1]:04x}       call func_{call[i]*2:06x}\n"); i+=2;continue
            if i in ld and i+2<b: fl(); q,r=ld[i]; o.write(f"  {i*2:06x}: {h[i]:04x} {h[i+1]:04x} {h[i+2]:04x}  r{r} = 0x{0x78000000+q:08x}{'  ; '+repr(S[q]) if q in S else ''}\n"); i+=3;continue
            if h[i]==0x4cd8: fl(); o.write(f"  {i*2:06x}: 4cd8            return\n"); i+=1;continue
            row.append((i,h[i])); i+=1
            if len(row)==8: fl()
        fl()
