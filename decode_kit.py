"""Full breakdown of a kit: pads -> instruments -> samples -> WAV files.
Usage: python3 decode_kit.py <kit_name>
Maps sample record <-> WAV by End Point frame-count match (robust)."""
import struct, os, sys, wave, glob

import mps10_settings as S

ROOT = S.korgmps10_dir()
BASE = S.default_bank()
def load(n): return open(BASE+'/'+n,'rb').read()
def u8(b,o): return b[o]
def u16(b,o): return struct.unpack_from('<H',b,o)[0]
def u32(b,o): return struct.unpack_from('<I',b,o)[0]
def nm(b,o,l): return b[o:o+l].split(b'\x00')[0].decode('latin1').strip()

kit=load('user_kit.dat'); inst=load('user_instrument.dat'); samp=load('user_sample.dat')

# --- WAV frame counts (for record<->WAV mapping) ---
wavs={}
for p in sorted(glob.glob(BASE+'/SAMPLE/*.WAV')):
    try:
        w=wave.open(p); wavs[os.path.basename(p)]=w.getnframes()
    except Exception as e:
        pass
# map frames -> wav name
frames_to_wav={}
for name,fr in wavs.items():
    frames_to_wav.setdefault(fr,[]).append(name)

# --- namespaces ---
SAMP_USER=0x2400; INST_USER=0x0BB8; KIT_USER=0x064
SAMP_END=0x4B0F; INST_END=0x1387
SAMP_REC=0x40; INST_REC=0x220; KIT_REC=0x370

def find_kit(name):
    for i in range(100):
        o=0x200+i*KIT_REC
        if nm(kit,o,24)==name:
            return i,o
    return None,None

def decode_instrument(num):
    """Return dict describing an instrument number, or None if preset/unavailable."""
    if not (INST_USER<=num<=INST_END):
        return {'preset':True,'num':num}
    idx=num-INST_USER; o=0x200+idx*INST_REC
    d={'preset':False,'num':num,'idx':idx,'name':nm(inst,o,24),
       'level':u8(inst,o+24),'transpose':u8(inst,o+25),'flag':u8(inst,o+29),
       'layers':[],'blocks':[]}
    # OSC1 velocity layers (8) @ 0x34 + 8*i  (Velocity Bottom)
    for i in range(8):
        d['layers'].append(u8(inst,o+0x34+8*i))
    # OSC1 sample blocks A-H (8) @ 0x74 + 16*i (Sample Number u16)
    for i in range(8):
        sn=u16(inst,o+0x74+16*i)
        d['blocks'].append(sn)
    # block DISP @ 0xF4 (8 bytes: layer->block)
    d['disp']=[u8(inst,o+0xF4+i) for i in range(8)]
    return d

def decode_sample(num):
    """Return dict for a user sample number, or None."""
    if not (SAMP_USER<=num<=SAMP_END):
        return None
    idx=num-SAMP_USER; o=0x200+idx*SAMP_REC
    return {'num':num,'idx':idx,'name':nm(samp,o,24),
            'start':u32(samp,o+24),'end':u32(samp,o+28),
            'loop':u8(samp,o+36),'beat':u8(samp,o+37),
            'cat':u8(samp,o+42),'flag':u8(samp,o+43)}

def wav_for_sample(s):
    """Find WAV file for a sample by End Point frame match, else by record index."""
    if s is None: return None
    # End Point is frames-1, so frames = end+1
    fr=s['end']+1
    cands=frames_to_wav.get(fr)
    if cands:
        return cands[0]
    # fallback: record index -> 000N.WAV if within 0..31
    if 0<=s['idx']<32:
        cand='%04d.WAV'%s['idx']
        if cand in wavs: return cand
    return None

# --- main ---
target=sys.argv[1] if len(sys.argv)>1 else 'JR3 Kit'
ki,ko=find_kit(target)
if ki is None:
    print('Kit not found:',target); sys.exit(1)

print('='*70)
print('KIT: %s   (kit index %d, user kit number 0x%03X)'%(target,ki,KIT_USER+ki))
print('='*70)
print('  KIT Level      :',u8(kit,ko+24))
print('  BPM Base PAD   :',hex(u8(kit,ko+25)),'(FF=No Assign)')
print('  Type           :',hex(u8(kit,ko+26)),'(00=valid, FF=invalid)')
print()
labels=['PAD%d'%(i+1) if i<10 else ('TRG '+'ABCD'[i-10]) if i<14 else 'PEDAL' for i in range(15)]
for i in range(15):
    po=ko+640+16*i
    num=u16(kit,po); lvl=u8(kit,po+4); pan=u8(kit,po+5)
    mode=u8(kit,po+9); eff=u8(kit,po+8)
    d=decode_instrument(num)
    print('─'*70)
    print('[%s]  instrument #%d (0x%04X)  level=%d pan=%d mode=%d eff=%d'%(labels[i],num,num,lvl,pan,mode,eff))
    if d is None:
        print('        (no instrument data)'); continue
    if num==0:
        print('        -> EMPTY (no instrument assigned)'); continue
    if d['preset']:
        print('        -> PRESET instrument #%d (not in user export; preset bank)'%num)
        continue
    print('        INSTR "%s"  idx=%d level=%d transpose=%d flag=%s'%(
        d['name'],d['idx'],d['level'],d['transpose'],'valid' if d['flag']==0 else 'INVALID'))
    print('        velocity layers (bottom):',d['layers'])
    print('        block DISP (layer->block):',d['disp'])
    print('        sample blocks A-H:')
    for b,sn in enumerate(d['blocks']):
        blk='ABCDEFGH'[b]
        if sn==0:
            print('          %s: (empty)'%blk); continue
        s=decode_sample(sn)
        if s is None:
            print('          %s: sample#0x%04X (preset/other bank)'%(blk,sn)); continue
        w=wav_for_sample(s)
        print('          %s: sample#0x%04X "%s"  end=%d  flag=%s  -> %s'%(
            blk,sn,s['name'],s['end'],'valid' if s['flag']==0 else 'INVALID', w or '(no WAV match)'))
print('='*70)
