import sys,re,collections
O,ver=sys.argv[1:3]
t=open(f'{O}/mapa_{ver}.txt').read().split('\nfunc_')[1:]
name={};used=collections.Counter()
for f in t:
    k=f[:6]; tx=[eval(x) for x in re.findall(r'    texto: (.*)',f)]
    if tx:
        n=re.sub(r'%\w+','',tx[0]); n='_'.join(re.findall(r'[A-Za-z0-9]+',n))[:40]
        if len(n)>4: used[n]+=1; name[k]=n+(f'_{used[n]}' if used[n]>1 else '')
nm=lambda k:f'func_{k}'+(f'<{name[k]}>' if k in name else '')
st=[0,0,0];tot=dec=0;out=[]
C={0x60:'if_eq',0x62:'if_ne',0x6e:'goto',0x6f:'goto'}
for f in t:
    L=[]
    for l in f.split('\n')[1:]:
        m=re.match(r'  ([0-9a-f]{6}): ((?:[0-9a-f]{4} ?)+)(.*)',l)
        if not m: L.append((None,None,l));continue
        w=[int(x,16) for x in m.group(2).split()]; L.append((int(m.group(1),16),w,m.group(3).strip()))
    ins=[]
    for a,w,c in L:
        if a is None: continue
        if c: ins.append((a,w,c)); continue
        for j,x in enumerate(w): ins.append((a+2*j,[x],''))
    R=[];i=0
    while i<len(ins):
        a,w,c=ins[i]
        while not c and w[-1]>>12==15 and i+1<len(ins) and not ins[i+1][2]: i+=1; w=w+ins[i][1]
        R.append([a,w,c]); i+=1
    bd={a for a,_,_ in R}; end=R[-1][0]+2*len(R[-1][1]) if R else 0; lab=set()
    for r in R:
        a,w,c=r; tot+=len(w)
        if c: r[2]=re.sub(r'func_(\w{6})',lambda m:nm(m.group(1)),c); dec+=len(w);continue
        x=w[0]
        if len(w)==1 and x>>12==6:
            o=x&0xff;o-=256*(o>>7);g=a+2*o;st[0]+=1;st[1]+=R[0][0]<=g<=end;st[2]+=g in bd
            if g in bd: lab.add(g); r[2]=f"{C.get(x>>8,'if_cond%x'%(x>>8&15))} -> L_{g:06x}"; dec+=1
        elif len(w)==1 and x>>8 in(0x1c,0x1d): r[2]='push regs';dec+=1
        elif len(w)==1 and x>>8 in(0x48,0x49): r[2]='pop regs';dec+=1
    k=f[:6]; hd=re.sub(r'func_(\w{6})',lambda m:nm(m.group(1)),f.split('\n')[0][6:])
    out.append(f"\n{nm(k)}{hd}\n"+''.join(l[2]+'\n' for l in L if l[0] is None and l[2].strip()))
    for a,w,c in R: out.append((f"L_{a:06x}:\n" if a in lab else '')+f"  {a:06x}: {' '.join('%04x'%x for x in w):<16} {c}\n")
open(f'{O}/mapa_{ver}.txt','w').writelines(out)
print(ver,'funcs',len(t),'nomeadas',len(name),'saltos',st[0],'na funcao %.1f%%'%(100*st[1]/st[0]),'em inicio de instrucao %.1f%%'%(100*st[2]/st[0]),'codigo entendido %.0f%%'%(100*dec/tot))
