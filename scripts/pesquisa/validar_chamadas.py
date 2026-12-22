import sys,struct,collections,bisect
d=open(sys.argv[1]+'/p9_170.bin','rb').read(); h=struct.unpack('<%dH'%(len(d)//2),d[:len(d)//2*2]); C=520000//2
st=sorted(i for i in range(1,C) if h[i]>>8 in(0x1c,0x1d) and h[i-1] in(0x4cd8,0)); SS=set(st)
fn=lambda i:bisect.bisect_right(st,i)-1
sx=lambda v,b:v-(1<<b) if v>>(b-1)&1 else v
off=lambda x:((x>>1)&15)|((x>>8&15)<<4)
for pre in(0,1):
  T=collections.defaultdict(collections.Counter)
  for i in range(2,C-2):
    if h[i]>>12!=14: continue
    if pre!=(h[i-1]>>12==15): continue
    if pre and h[i-2]>>12==15: continue
    x=h[i]&0xfff; k=(x>>5&7,x&1)
    if pre: t=i-1+(sx(h[i-1]&0xfff,12)<<8)+off(x)
    else: t=i+sx(off(x),8)
    c=T[k]; c['n']+=1; c['start']+=t in SS; c['samefn']+=(0<=t<C and fn(t)==fn(i))
  print('prefixed' if pre else 'bare',{k:dict(v) for k,v in sorted(T.items())})
