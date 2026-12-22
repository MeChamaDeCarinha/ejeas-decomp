import sys,struct,collections,time
T0=time.time()
d=open(sys.argv[1]+'/p9_170.bin','rb').read(); h=struct.unpack('<%dH'%(len(d)//2),d[:len(d)//2*2]); C=0x7c000//2
starts={i for i in range(1,C) if (h[i]>>8 in(0x1c,0x1d)) and h[i-1] in(0x4cd8,0)}
one=[(i,h[i]&0xfff,h[i+1]&0xfff) for i in range(1,C-1) if h[i]>>12==15 and h[i-1]>>12!=15 and h[i+1]>>12==14 and h[i+1]&1]
sx=lambda v:v-4096 if v&0x800 else v
print('n',len(one),'starts',len(starts),'chance %.3f'%(len(starts)/C))
# stratify by low nibble using approx decode
for nib in range(1,16,2):
    sub=[o for o in one if o[2]&15==nib]; best=[]
    for pw in(7,8,9,10,11):
        for adj in range(-4,300 if pw==8 else 5):
            best.append((sum((i+adj+(sx(p)<<pw)+(x>>4)) in starts for i,p,x in sub)/len(sub),pw,adj))
    print('nib',nib,len(sub),[(round(a,3),b,c) for a,b,c in sorted(best,reverse=True)[:3]])
# greedy learning of each low bit's weight (halfwords), given prefix weight
allbest=[]
smp=one[::4]
for pw in(7,8,9,10,11,12):
  W=[2**k for k in range(0,20)]
  w=[0]*12
  # initialise: natural order for bits 4..11
  for b in range(4,12): w[b]=1<<(b-4)
  def score(w,ss,adj=0): return sum((i+adj+(sx(p)<<pw)+sum(w[b] for b in range(1,12) if x>>b&1)) in starts for i,p,x in ss)/len(ss)
  cur=max((score(w,smp,a),a) for a in(-2,-1,0,1,2)); adj=cur[1]; cur=cur[0]
  for rnd in range(2):
    for b in range(1,12):
      c=max((score(w[:b]+[v]+w[b+1:],smp,adj),v) for v in [0]+[2**k for k in range(0,13)]+[2**k<<12 for k in range(1,9)])
      if c[0]>cur: cur=c[0]; w[b]=c[1]
    if time.time()-T0>50: break
  allbest.append((round(cur,3),pw,adj,w[1:])); print(allbest[-1],flush=True)
  if time.time()-T0>50: break
