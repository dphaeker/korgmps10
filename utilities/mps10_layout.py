"""mps10_layout.py — edit one OSC's Block Layout as a list of layers.

The device stores, per OSC, 8 velocity-layer records (8 bytes each at
osc+20: Velocity Bottom, Num Of Round Robin, ...) and 8 sample blocks A-H
(16 bytes each at osc+84). Layers that are on come first; a layer with N
round robins uses N+1 consecutive blocks; the last layer that is on starts
at velocity 1 (device-made INSTs all look like that).

Here a layout is a plain list of layers, each {'rec': bytes(8), 'blocks':
[bytes(16), ...]}, plus the spare blocks nobody uses. load() reads it,
store() writes it back (round robin counts, block order, layers that are
off) so edits are simple list operations.
"""
import mps10_format as F

MAX_BLOCKS = 8


def _base(buf, inst_idx, osc_base):
    return F.record_offset('instrument', inst_idx) + osc_base


def load(buf, inst_idx, osc_base):
    """-> (layers, spares) for the layers that are on (a prefix)."""
    b = _base(buf, inst_idx, osc_base)
    rows = F.osc_block_layout(buf, F.record_offset('instrument', inst_idx),
                              osc_base)
    layers, used = [], set()
    for li, row in enumerate(rows):
        if not row['velocity_bottom']:
            break
        blocks = []
        for _c, _l, bi, _sn in row['cells']:
            blocks.append(bytes(buf[b + 84 + 16 * bi:b + 100 + 16 * bi]))
            used.add(bi)
        layers.append({'rec': bytes(buf[b + 20 + 8 * li:b + 28 + 8 * li]),
                       'blocks': blocks})
    spares = [bytes(buf[b + 84 + 16 * k:b + 100 + 16 * k])
              for k in range(8) if k not in used]
    return layers, spares


def block_count(layers):
    return sum(len(l['blocks']) for l in layers)


def store(buf, inst_idx, osc_base, layers, spares=()):
    """Write *layers* back. Raises ValueError for an impossible layout."""
    layers = [l for l in layers if l['blocks']]
    if not layers:
        raise ValueError('An INST needs at least one block.')
    if block_count(layers) > MAX_BLOCKS:
        raise ValueError('Only %d blocks fit in one OSC.' % MAX_BLOCKS)
    b = _base(buf, inst_idx, osc_base)
    order = [blk for l in layers for blk in l['blocks']]
    rest = list(spares) + [bytes(16)] * MAX_BLOCKS
    order += rest[:MAX_BLOCKS - len(order)]
    for k, data in enumerate(order):
        buf[b + 84 + 16 * k:b + 100 + 16 * k] = data
    for li in range(8):
        if li < len(layers):
            rec = bytearray(layers[li]['rec'])
            if not rec[0]:
                rec[0] = 1
            rec[1] = len(layers[li]['blocks']) - 1
        else:
            rec = bytearray(8)
        buf[b + 20 + 8 * li:b + 28 + 8 * li] = rec
    # the last layer catches the softest hits
    buf[b + 20 + 8 * (len(layers) - 1)] = 1
    return layers


def remove(layers, cells):
    """Remove blocks at (layer, column) *cells*. Layers left empty go away
    (the ones below move up). Returns the removed block data."""
    gone = []
    for li, col in sorted(cells, reverse=True):
        if li < len(layers) and col < len(layers[li]['blocks']):
            gone.append(layers[li]['blocks'].pop(col))
    layers[:] = [l for l in layers if l['blocks']]
    return gone


def with_sample(block, sample_num):
    d = bytearray(block)
    d[0:2] = int(sample_num).to_bytes(2, 'little')
    return bytes(d)


def sample_of(block):
    return int.from_bytes(block[0:2], 'little')


def add_round_robins(layers, li, sample_nums, template):
    """Append *sample_nums* as round robins of layer *li*, each a copy of
    *template* block with its sample swapped. Returns how many fit."""
    room = MAX_BLOCKS - block_count(layers)
    nums = list(sample_nums)[:max(0, room)]
    for n in nums:
        layers[li]['blocks'].append(with_sample(template, n))
    return len(nums)


def add_layers(layers, at, sample_nums, template):
    """Insert one new velocity layer per sample at position *at* (each with
    one block), then spread the velocities evenly. Returns how many fit."""
    room = MAX_BLOCKS - block_count(layers)
    nums = list(sample_nums)[:max(0, room)]
    rec = bytes(8)
    for k, n in enumerate(nums):
        layers.insert(at + k, {'rec': rec,
                               'blocks': [with_sample(template, n)]})
    spread(layers)
    return len(nums)


def spread(layers):
    """Even velocity split, loudest layer first: 8 layers give the device's
    own 113, 97, ... 17, 1."""
    n = len(layers)
    for i, l in enumerate(layers):
        rec = bytearray(l['rec'])
        rec[0] = 1 + (128 * (n - 1 - i)) // n
        l['rec'] = bytes(rec)
