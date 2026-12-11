"""Bounded checksum solver.
1) Test exact weight families w=f(offset) directly across every file in both banks.
2) If none match, attempt an affine weight w = a*x + b (mod 65536) solved from two
   files and verified against all others.
Payload starts at 0x200; record sizes per file type."""
import glob, os, struct

import mps10_settings as S

ROOT = S.korgmps10_dir()
REC = {'user_sample.dat':0x40,'user_instrument.dat':0x220,'user_kit.dat':0x370,
       'user_instcategory.dat':26,'user_samplecategory.dat':26}

def load_all():
    out=[]
    for tag,root in [('U02',ROOT+'/MPS_10/ALL_DATA2/User02'),
                     ('U01',ROOT+'/MPS_10/ALL_DATA2/User01')]:
        for f in sorted(glob.glob(root+'/*.dat')):
            b=open(f,'rb').read()
            cs=struct.unpack_from('<H',b,0x10)[0]
            out.append((tag,os.path.basename(f),b,cs))
    return out

def weighted(b, wf):
    """sum over payload bytes of wf(x, byte) mod 65536, x = absolute offset."""
    s=0
    for x in range(0x200, len(b)):
        s=(s + wf(x, b[x])) & 0xFFFF
    return s

FAMILIES = {
    'w=1':        lambda x,v: v,
    'w=x':        lambda x,v: x*v,
    'w=x+1':      lambda x,v: (x+1)*v,
    'w=x^2':      lambda x,v: (x*x)*v,
    'w=recidx':   lambda x,v: ((x-0x200)//REC.get('user_kit.dat',1))*v,  # placeholder
    'w=inrec':    lambda x,v: ((x-0x200) % 0x370)*v,
}
# per-file record index / in-record need the right rec size; handle in a dedicated pass
def weighted_rec(b, name, mode):
    rs = REC.get(name, 1)
    s=0
    for x in range(0x200, len(b)):
        v=b[x]
        if mode=='recidx': w=(x-0x200)//rs
        elif mode=='inrec': w=(x-0x200)%rs
        elif mode=='recx': w=((x-0x200)//rs)*((x-0x200)%rs)
        s=(s + w*v) & 0xFFFF
    return s

files=load_all()
print('=== exact weight-family test (must match ALL files) ===')
for fam in ['w=1','w=x','w=x+1','w=x^2']:
    ok=all(weighted(b,FAMILIES[fam])==cs for _,_,b,cs in files)
    print('  %-8s -> %s'%(fam,'MATCH ALL' if ok else 'no'))
for mode in ['recidx','inrec','recx']:
    ok=all(weighted_rec(b,name,mode)==cs for _,name,b,cs in files)
    print('  %-8s -> %s'%(mode,'MATCH ALL' if ok else 'no'))

print('\n=== affine weight w = a*x + b  (mod 65536), solved from 2 files, verified on all ===')
# For each file: C = a*Sx + b*S1  where Sx=sum x*v, S1=sum v  (mod 65536)
def S(b):
    sx=s1=0
    for x in range(0x200,len(b)):
        sx=(sx + x*b[x]) & 0xFFFF
        s1=(s1 + b[x]) & 0xFFFF
    return sx,s1
data=[(name,)+S(b)+(cs,) for _,name,b,cs in files]
# solve a,b from first two files with S1 invertible, else brute over a with b from eq
def egcd(a,b):
    if b==0: return (a,1,0)
    g,x,y=egcd(b,a%b); return (g,y,x-(a//b)*y)
def modinv(a,m):
    g,x,y=egcd(a%m,m)
    return (x%m) if g==1 else None
solved=None
for i in range(len(data)):
    for j in range(i+1,len(data)):
        n1,sx1,s11,c1=data[i]; n2,sx2,s21,c2=data[j]
        det=(sx1*s21 - sx2*s11)
        inv=modinv(det,65536)
        if inv is None: continue
        a=((c1-c2)*inv)%65536
        # b from file i
        inv2=modinv(s11,65536)
        if inv2 is None:
            # solve a*x+b*s1=c mod 65536 for b when s1 even: brute small set
            bs=[((c1-a*sx1)*pow(2,k,65536))%65536 for k in range(0)]  # skip
            continue
        b=((c1-a*sx1)*inv2)%65536
        # verify all
        if all(((a*sx+b*s1)&0xFFFF)==c for _,sx,s1,c in data):
            solved=(a,b,n1,n2); break
    if solved: break
if solved:
    print('  SOLVED: w = %d*x + %d  (from %s & %s)'%(solved[0],solved[1],solved[2],solved[3]))
else:
    print('  no consistent affine weight across files')
