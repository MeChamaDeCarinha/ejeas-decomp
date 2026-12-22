import sys,re,struct,collections
D={}
for v in('170','140'):
    d=open(f'{sys.argv[1]}/p9_{v}.bin','rb').read(); h=struct.unpack('<%dH'%(len(d)//2),d[:len(d)//2*2]); C=min(m.start() for m in re.finditer(rb'(?:[\x20-\x7e\n]{8,}\x00){4}',d))//2
    S={m.start():m.group()[:-1].decode() for m in re.finditer(rb'(?<=\x00)[\x20-\x7e\n\r\t]{4,}\x00',d) if m.start()>=C*2}
    L=[(i,h[i+1]&0xfff,h[i+2]) for i in range(1,C-2) if h[i]==0xf780 and h[i+1]>>12==15 and h[i+2]>>12 in(4,5,6,7)]
    g=collections.defaultdict(set)
    for _,p,x in L: g[(p>>4,x>>10&15)].add(x&0x3ff)
    print('==',v)
    for k,xs in sorted(g.items()):
        if len(xs)<5: continue
        r=sorted(((sum((B<<10)+x in S for x in xs),B) for B in range(C*2>>10,(len(d)>>10)+1)),reverse=True)
        print('k=%x t=%s'%(k[0],format(k[1],'04b')),'n',len(xs),'| best',[(n,hex(B<<10)) for n,B in r[:3]],'| k<<13=',hex(k[0]<<13))
