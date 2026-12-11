import struct, os, zlib
import mps10_settings as S
ROOT = S.korgmps10_dir()
pts = {
 'U2_kit':   (open(ROOT+'/MPS_10/ALL_DATA2/User02/user_kit.dat','rb').read(), 0x8de6),
 'U1kit_A':  (open(ROOT+'/MPS_10/ALL_DATA2/User01/user_kit.dat','rb').read(), 0x0bdb),
 'U1kit_B':  (open(ROOT+'/MPS_10_edit/ALL_DATA2/User01/user_kit.dat','rb').read(), 0x02ab),
 'U2_inst':  (open(ROOT+'/MPS_10/ALL_DATA2/User02/user_instrument.dat','rb').read(), 0x2395),
 'U2_rec':   (open(ROOT+'/MPS_10/ALL_DATA2/User02/user_recorder.dat','rb').read(), 0xb31b),
}
def ref(v,n):
    r=0
    for i in range(n): r=(r<<1)|((v>>i)&1)
    return r
def crc16(poly,init,refin,refout,xorout,data):
    crc=init
    for byte in data:
        if refin: byte=ref(byte,8)
        crc^=byte<<8
        for _ in range(8): crc=((crc<<1)^poly)&0xFFFF if crc&0x8000 else (crc<<1)&0xFFFF
    if refout: crc=ref(crc,16)
    return (crc^xorout)&0xFFFF

# Standard CRC16 catalog: name:(poly,init,refin,refout,xorout)
catalog = {
 'ARC':(0x8005,0,False,True,0),'KERMIT':(0x1021,0x0000,True,True,0),'X-25':(0x1021,0xFFFF,True,True,0xFFFF),
 'CCITT-FALSE':(0x1021,0xFFFF,False,False,0),'UMTS':(0x8408,0xFFFF,False,False,0),'AUG-CCITT':(0x1021,0x1D0F,False,False,0),
 'T10-DIF':(0x8BB7,0x0000,False,False,0x0000),'T10-DIF-XOR':(0x8BB7,0x0000,False,False,0xFFFF),
 'TELFORD':(0x1207,0,False,True,0),'DNP':(0x3D65,0xFFFF,False,False,0xFFFF),'INTERLINK':(0x8408,0,False,True,0),
 'RIDE':(0x8005,0,False,False,0),'RIDE-7':(0x008D,0,False,True,0),'M17C':(0x5F35,0xFFFF,False,False,0),
 'X25':(0x9061,0xFFFF,False,False,0xFFFF),'CRC-16-USB':(0x8005,0xFFFF,True,True,0xFFFF),'XMODEM':(0x1021,0x0000,False,False,0),
 'X-25-2':(0x1021,0xFFFF,False,False,0xFFFF),'LTC':(0x1021,0xFFFF,False,False,0xFFFF),'DVB-S2':(0x0589,0xFFFF,False,False,0),
 'I-CODE':(0x1021,0xB2AA,False,False,0),'CDMA2000':(0xC867,0xFFFF,False,False,0),'GENIBUS':(0x1021,0xFFFF,False,False,0xFFFF),
 'MAXIM':(0x8005,0x0000,True,True,0),'KERMIT2':(0x1021,0x0000,True,True,0xFFFF),'CRC-16-IBM':(0x5F35,0x0000,True,True,0),
 'CRC-16/CD-MA':(0x8BB7,0x0000,False,False,0),'CRC-16/CCITT-TERM':(0x1021,0x4491,False,False,0),
 'CRC-16-EN-13757':(0x3962,0xFFFF,False,True,0xFFFF),'CRC-16/EN-13757-2':(0x3962,0xFFFF,True,True,0xFFFF),
 'CRC-16-CMS':(0x8005,0xDAAA,False,False,0),'CRC-16-DCT4':(0x3D65,0x1D0F,False,False,0),'CRC-16/T10':(0x8BB7,0,False,False,0),
}
regions={'payload':lambda b:b[0x200:],'exck':lambda b:(b[0:0x10]+b[0x14:]),'from14':lambda b:b[0x14:],'full':lambda b:b,'hdr':lambda b:b[0:0x10]}
print('== testing standard CRC16 catalog (need ALL points) ==')
for rn,reg in regions.items():
    for name,p in catalog.items():
        good=all(crc16(*p,data)==ck for data,ck in ((reg(b),ck) for b,ck in pts.values()))
        if good: print('  MATCH', rn, name, p)
        # partial
    # crc32 low16
    c=all((zlib.crc32(reg(b))&0xFFFF)==ck for b,ck in pts.values())
    if c: print('  MATCH-CRC32low16', rn)
    c2=all((zlib.crc32(reg(b))>>16 &0xFFFF)==ck for b,ck in pts.values())
    if c2: print('  MATCH-CRC32hi16', rn)
# Also: report, for payload region, which catalog entries match the MOST points
print('\n== best partial (payload region) ==')
def score(fn):
    return sum(1 for b,ck in pts.values() if fn(b)==ck)
res=[]
for name,p in catalog.items():
    res.append((score(lambda b,p=p: crc16(*p,b[0x200:])), name))
res.append((score(lambda b: zlib.crc32(b[0x200:])&0xFFFF),'crc32low16'))
res.append((score(lambda b: zlib.crc32(b[0x200:])>>16&0xFFFF),'crc32hi16'))
res.sort(reverse=True)
for s,n in res[:6]: print(f'  {s}/5  {n}')