"""Decode User02 .dat records using the MPS-10 MIDI Implementation tables.
Confirms: parameter No. == byte offset, number namespaces, pad->instrument, sample refs."""
import struct
import mps10_settings as S
BASE = S.default_bank()
def load(n): return open(BASE+'/'+n,'rb').read()
def u8(b,o): return b[o]
def u16(b,o): return struct.unpack_from('<H',b,o)[0]
def u32(b,o): return struct.unpack_from('<I',b,o)[0]
def name(b,o,l): return b[o:o+l].split(b'\x00')[0].decode('latin1')

samp=load('user_sample.dat'); inst=load('user_instrument.dat'); kit=load('user_kit.dat')

print('=== SAMPLE record 0 (cymbal) @0x200 — TABLE 3 ===')
o=0x200
print(' name        :',name(samp,o,24))
print(' Start Point :',u32(samp,o+24))
print(' End Point   :',u32(samp,o+28),'  (WAV 0000 frames-1 = 712833)')
print(' Loop Point  :',u32(samp,o+32))
print(' Loop On/Off :',u8(samp,o+36))
print(' Beat        :',u8(samp,o+37))
print(' Category    :',u8(samp,o+42))
print(' Flag        :',hex(u8(samp,o+43)),'(00=valid, FF=invalid)')
print(' => user sample number = 0x2400 + 0 = 0x2400')

print('\n=== INSTRUMENT "SNARE" @0x420 — TABLE 2 ===')
o=0x420
print(' name        :',name(inst,o,24))
print(' INST Level  :',u8(inst,o+24),'(0-100)')
print(' Transpose   :',hex(u8(inst,o+25)))
print(' OSC2 On/Off :',u8(inst,o+27))
print(' Category    :',hex(u8(inst,o+28)))
print(' Flag        :',hex(u8(inst,o+29)),'(00=valid)')
print(' -- OSC1 velocity layers (Velocity Bottom) --')
vb=[u8(inst,o+52+8*i) for i in range(8)]
print('   ',vb,'(8 layers, thresholds)')
print(' -- OSC1 sample blocks A-H: Sample Number --')
blocks=[u16(inst,o+116+16*i) for i in range(8)]
print('   ',[hex(x) for x in blocks])
print('   as user-sample record indices (num-0x2400):',[x-0x2400 for x in blocks])
print(' -- Block DISP (layer->block) @244 --')
print('   ',[u8(inst,o+244+i) for i in range(8)])

print('\n=== KIT "TomTom" @0x200 — TABLE 1 ===')
o=0x200
print(' name        :',name(kit,o,24))
print(' KIT Level   :',u8(kit,o+24))
print(' BPM Base PAD:',hex(u8(kit,o+25)))
print(' Type        :',hex(u8(kit,o+26)),'(00=valid)')
print(' -- PAD instruments @640 (15 pads x 16 bytes) --')
for i in range(15):
    po=o+640+16*i
    instr=u16(kit,po)
    lvl=u8(kit,po+4)
    if i<10: label='PAD%d'%(i+1)
    elif i<14: label='TRG '+'ABCD'[i-10]
    else: label='PEDAL'
    ns='user' if 0x0BB8<=instr<=0x1387 else ('preset' if instr<0x0BB8 else 'exp')
    print(f'   {label:6s} inst#{instr:4d} (0x{instr:04x}) [{ns}]  level={lvl}')
