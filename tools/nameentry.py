"""Latin names in the name entry screen (CMD2 overlay; notes/engine.md "Name entry").

One dialog, two modes (obj+0x168): 1 = officer, family name obj+0x228 and given name obj+0x231
([9] each: 8 bytes + NUL, like the officer records; lengths obj+0x254 / +0x258), 0 = one name
obj+0x23a ([13], length +0x25c). The original writes one 2-byte character into the cell under
the cursor (obj+0x260: 0-3 family, 4-7 given), so 4 characters filled a name. Here:

  - a Latin letter, digit, space, ' - . is stored as one ASCII byte: 8 letters per name (12 in
    the one-name mode), the record size stays the same. Kana keep their 2 bytes;
  - the first cell of each field is widened to the whole field and draws the name as one string
    (the other cells stay empty): letters have their natural spacing and the cursor highlights
    the field being edited (cell 0 or 4);
  - typing appends to the end of that field, delete removes its last character (in an empty
    given name it goes back to the family name), L1 / R1 switch field;
  - the ABC button opens the letter grid itself (LIST) and typing stays on it. The original
    kanji flow (a kana, then the kanji with that reading, back to the kana) had no use left;
    its list code (0x801b287c-0x801b2b9f) is where most of this goes.
"""
import hashlib, os, sys

sys.path.insert(0, os.path.dirname(__file__))
import asm, progstr
from asm import hi, lo

FAMILY, GIVEN, SINGLE = 0x228, 0x231, 0x23a
LEN_F, LEN_G, LEN_S = 0x254, 0x258, 0x25c
OFFICER, MODE, CURSOR = 0x168, 0x16c, 0x260
LISTBUF, COUNT, LISTPTR, INDEX, PAGE = 0x151c, 0x183c, 0x184c, 0x1850, 0x1858
MOVE, GRID_SIZE = 0x801b30c4, 0x801b2dbc                        # cursor(obj, forward, n); (obj, &cols, &rows)
SET_TEXT, SET_STATE, BEGIN, END = 0x8003849c, 0x8002e058, 0x8003c794, 0x8003cbf0
CELLS, CELL = 0x3b4, 0x38                                       # name cells (text objects)
LAYOUT12, SHOW_LIST = 0x801b3f90, 0x801b2ba0                    # 12-column cell positions; (obj, mode, first)

ONE_BYTE = {0x8140: 0x20, 0x8166: 0x27, 0x817C: 0x2D, 0x8144: 0x2E}
RUNS = [(0x8260, 26, 'A'), (0x8281, 26, 'a'), (0x824F, 10, '0')]
BLANK = 0x2020                                                  # empty, unselectable cell
LIST = ([0x8260 + i for i in range(26)] + [0x8281 + i for i in range(26)] + list(ONE_BYTE)
        + [BLANK] * 4 + [0x824F + i for i in range(10)])        # 60 cells a page, 12 a row

# original code replaced (start, end); AREA_SHA1 = both together
AREAS = [(0x801b287c, 0x801b2ba0), (0x801b32d4, 0x801b38c8), (0x801b2fa0, 0x801b30c4)]


def routines():
    """[(entry label, lines)]: appended one after the other; labels are shared."""
    save = lambda n: [('addiu', 'sp', 'sp', -n), ('sw', 'ra', n - 4, 'sp'), ('sw', 's0', n - 8, 'sp'),
                      ('addu', 's0', 'a0', 'zero')]
    done = lambda n: [('lw', 'ra', n - 4, 'sp'), ('lw', 's0', n - 8, 'sp'), ('jr', 'ra'), ('addiu', 'sp', 'sp', n)]

    def info(buf, length, size, first, last):
        return [('addiu', 't3', 'a0', buf), ('addiu', 't4', 'a0', length), ('addiu', 't5', 'zero', size),
                ('addiu', 't6', 'zero', first), ('jr', 'ra'), ('addiu', 't7', 'zero', last)]
    a = [
        # field(obj): t3 = buffer, t4 = &length, t5 = max bytes, t6 / t7 = first / last cell
        'field:',
        ('lw', 'v0', OFFICER, 'a0'), ('lw', 'v1', CURSOR, 'a0'),
        ('beqz', 'v0', 'single'), ('sltiu', 'at', 'v1', 4),
        ('beqz', 'at', 'given'), ('nop',),
        *info(FAMILY, LEN_F, 8, 0, 3),
        'given:', *info(GIVEN, LEN_G, 8, 4, 7),
        'single:', *info(SINGLE, LEN_S, 12, 0, 5),
        # goto(obj, cell)
        'goto:',
        ('lw', 'v0', CURSOR, 'a0'), ('nop',),
        ('subu', 'a2', 'a1', 'v0'),
        ('beqz', 'a2', 'goto_end'), ('nop',),
        ('bgtz', 'a2', 'goto_move'), ('addiu', 'a1', 'zero', 1),
        ('subu', 'a2', 'zero', 'a2'), ('addu', 'a1', 'zero', 'zero'),
        'goto_move:', ('j', MOVE), ('nop',),
        'goto_end:', ('jr', 'ra'), ('nop',),
        # letters(obj): the letter list
        'letters:',
        ('lui', 't0', ('hi', 'list')), ('addiu', 't0', 't0', ('lo', 'list')),
        ('addiu', 't1', 'a0', LISTBUF), ('addiu', 't2', 'zero', len(LIST) * 2),
        'letters_loop:',
        ('lbu', 'v0', 0, 't0'), ('addiu', 't0', 't0', 1), ('sb', 'v0', 0, 't1'),
        ('addiu', 't2', 't2', -1),
        ('bgtz', 't2', 'letters_loop'), ('addiu', 't1', 't1', 1),
        ('addiu', 'v0', 'zero', len(LIST)), ('jr', 'ra'), ('sw', 'v0', COUNT, 'a0'),
        # open(obj): first grid of the dialog (instead of SHOW_LIST for the kana mode)
        'open:', *save(0x18),
        ('jal', LAYOUT12), ('nop',),
        ('jal', 'letters'), ('addu', 'a0', 's0', 'zero'),
        ('addu', 'a0', 's0', 'zero'), ('addiu', 'a1', 'zero', 1),
        ('jal', SHOW_LIST), ('addu', 'a2', 'zero', 'zero'),
        *done(0x18),
        'list:',
    ]
    b = [
        'right:', *save(0x18),
        ('lw', 'v0', OFFICER, 's0'), ('lw', 'v1', LEN_F, 's0'),
        ('beqz', 'v0', 'right_end'), ('nop',),
        ('beqz', 'v1', 'right_end'), ('nop',),
        ('lw', 'v0', CURSOR, 's0'), ('nop',), ('sltiu', 'at', 'v0', 4),
        ('beqz', 'at', 'right_end'), ('nop',),
        ('jal', 'goto'), ('addiu', 'a1', 'zero', 4),
        ('jal', 'redraw'), ('addu', 'a0', 's0', 'zero'),
        'right_end:', *done(0x18),
        'left:', *save(0x18),
        ('lw', 'v0', OFFICER, 's0'), ('lw', 'v1', CURSOR, 's0'),
        ('beqz', 'v0', 'left_end'), ('sltiu', 'at', 'v1', 4),
        ('bnez', 'at', 'left_end'), ('nop',),
        ('jal', 'goto'), ('addu', 'a1', 'zero', 'zero'),
        ('jal', 'redraw'), ('addu', 'a0', 's0', 'zero'),
        'left_end:', *done(0x18),
        # append(obj): the character of the grid cell INDEX of page PAGE
        'append:', *save(0x28),
        ('addiu', 'a1', 'sp', 0x10), ('jal', GRID_SIZE), ('addiu', 'a2', 'sp', 0x14),
        ('lw', 't0', 0x10, 'sp'), ('lw', 't1', 0x14, 'sp'), ('nop',),
        ('mult', 't0', 't1'), ('lw', 't2', PAGE, 's0'), ('mflo', 't0'), ('nop',), ('nop',),
        ('mult', 't0', 't2'), ('lw', 't1', INDEX, 's0'), ('mflo', 't0'),
        ('addu', 't0', 't0', 't1'), ('sll', 't0', 't0', 1),
        ('lw', 't1', LISTPTR, 's0'), ('nop',), ('addu', 't0', 't0', 't1'),
        ('lbu', 't8', 0, 't0'), ('lbu', 't9', 1, 't0'),
        ('jal', 'field'), ('addu', 'a0', 's0', 'zero'),
        ('lw', 'v1', 0, 't4'), ('sll', 't0', 't8', 8), ('or', 't0', 't0', 't9'),      # v1 = length, t0 = code
        ('addu', 't1', 't3', 'v1'),                                                  # t1 = end of the name
    ]
    for code, n, ch in RUNS:
        b += [('ori', 'at', 'zero', code), ('subu', 't2', 't0', 'at'), ('sltiu', 'at', 't2', n),
              ('bnez', 'at', 'one'), ('addiu', 'v0', 't2', ord(ch))]
    for code, ch in ONE_BYTE.items():
        b += [('ori', 'at', 'zero', code), ('beq', 't0', 'at', 'one'), ('addiu', 'v0', 'zero', ch)]
    b += [
        ('addiu', 'v1', 'v1', 2),
        ('slt', 'at', 't5', 'v1'), ('bnez', 'at', 'append_end'), ('nop',),
        ('sb', 't8', 0, 't1'), ('sb', 't9', 1, 't1'),
        ('b', 'stored'), ('sb', 'zero', 2, 't1'),
        'one:',
        ('slt', 'at', 'v1', 't5'), ('beqz', 'at', 'append_end'), ('addiu', 'v1', 'v1', 1),
        ('sb', 'v0', 0, 't1'), ('sb', 'zero', 1, 't1'),
        'stored:',
        ('bne', 'v1', 't5', 'append_show'), ('sw', 'v1', 0, 't4'),
        ('jal', 'right'), ('addu', 'a0', 's0', 'zero'),       # family name full: on to the given name
        'append_show:',
        ('jal', 'redraw'), ('addu', 'a0', 's0', 'zero'),
        'append_end:', *done(0x28),
        # delete(obj): v1 = length, t0 = scan offset, t1 = start of the last character
        'delete:', *save(0x18),
        ('jal', 'field'), ('nop',),
        ('lw', 'v1', 0, 't4'), ('addu', 't0', 'zero', 'zero'),
        ('bnez', 'v1', 'scan'), ('nop',),
        ('jal', 'left'), ('nop',),
        ('b', 'delete_end'), ('nop',),
        'scan:',
        ('addu', 't1', 't0', 'zero'), ('addu', 't2', 't3', 't0'), ('lbu', 'v0', 0, 't2'),
        ('addiu', 't0', 't0', 1),
        ('sltiu', 'at', 'v0', 0x81), ('bnez', 'at', 'next'), ('addiu', 'a1', 'v0', -0xA0),
        ('sltiu', 'at', 'a1', 0x40), ('bnez', 'at', 'next'), ('nop',),                # A0-DF: 1 byte
        ('addiu', 't0', 't0', 1),
        'next:',
        ('slt', 'at', 't0', 'v1'), ('bnez', 'at', 'scan'), ('nop',),
        ('sb', 'zero', 0, 't2'), ('sb', 'zero', 1, 't2'), ('sw', 't1', 0, 't4'),
        ('jal', 'redraw'), ('addu', 'a0', 's0', 'zero'),
        'delete_end:', *done(0x18),
    ]
    c = [
        # redraw(obj): the names as whole strings in the first cell of their field
        'redraw:', *save(0x18),
        ('jal', BEGIN), ('nop',),
        ('lw', 'v0', OFFICER, 's0'), ('addiu', 'a0', 's0', CELLS),
        ('beqz', 'v0', 'redraw_last'), ('addiu', 'a1', 's0', SINGLE),
        ('jal', SET_TEXT), ('addiu', 'a1', 's0', FAMILY),
        ('addiu', 'a0', 's0', CELLS + 4 * CELL), ('addiu', 'a1', 's0', GIVEN),
        'redraw_last:', ('jal', SET_TEXT), ('nop',),
        ('jal', END), ('addu', 'a0', 's0', 'zero'),
        *done(0x18),
        # lit(cell): translucent state with blend mode 1
        'lit:', ('lui', 'a1', 1), ('j', SET_STATE), ('ori', 'a1', 'a1', 1),
        # cell_init(cell, 2): s0 = cell number, s4 = obj. Size: first cell = the field, others 16 px
        'cell_init:',
        ('addiu', 'sp', 'sp', -0x18), ('sw', 'ra', 0x10, 'sp'), ('sw', 'a0', 0x14, 'sp'),
        ('jal', SET_STATE), ('nop',),
        ('lw', 'v1', OFFICER, 's4'), ('lw', 'a0', 0x14, 'sp'),
        ('beqz', 'v1', 'cell_single'), ('addu', 'v0', 's0', 'zero'),
        ('andi', 'v0', 's0', 3), ('b', 'cell_size'), ('addiu', 'a1', 'zero', 0x40),
        'cell_single:', ('addiu', 'a1', 'zero', 0x60),
        'cell_size:', ('beqz', 'v0', 'cell_set'), ('nop',),
        ('addiu', 'a1', 'zero', 0x10),
        'cell_set:',
        ('lw', 't9', 0, 'a0'), ('nop',), ('lw', 't9', 0x34, 't9'), ('nop',),
        ('jalr', 't9'), ('addiu', 'a2', 'zero', 0x18),
        ('lw', 'ra', 0x10, 'sp'), ('nop',), ('jr', 'ra'), ('addiu', 'sp', 'sp', 0x18),
    ]
    return a, b, c


# single instructions: (va, original, new); labels as targets
POKES = [
    # open on the letter grid
    (0x801b3ae0, ('addiu', 'v0', 'zero', 4), ('addiu', 'v0', 'zero', 1)),
    (0x801b3afc, ('jal', 0x801b2ba0), ('jal', 'open')),
    # ABC button: mode 1 (letters), filled by letters() (a1 = kana group, unused)
    (0x801b52f0, ('addiu', 's2', 'zero', 4), ('addiu', 's2', 'zero', 1)),
    (0x801b546c, ('jal', 0x801b2ad8), ('jal', 'letters')),
    # after typing in mode 1: stay (the original went back to the kana grid)
    (0x801b53a4, ('bne', 'v0', 'at', 0x801b53b8), ('b', 0x801b53b8)),
    # Circle in mode 1: to the buttons / cancel like the other grids, not back to the kana grid
    (0x801b5154, ('bne', 'v0', 'at', 0x801b5214), ('b', 0x801b51a8)),
    (0x801b51ec, ('addiu', 'at', 'zero', 4), ('addiu', 'at', 'zero', 1)),
    # typing, delete, L1, R1
    (0x801b5394, ('jal', 0x801b3574), ('jal', 'append')),
    (0x801b5248, ('jal', 0x801b37f8), ('jal', 'delete')),
    (0x801b50b0, ('jal', 0x801b33d0), ('jal', 'left')),
    (0x801b50c0, ('jal', 0x801b32d4), ('jal', 'right')),
    # name cells: widths, redraw, first cursor position = first cell of a field
    (0x801b4230, ('jal', 0x8002e058), ('jal', 'cell_init')),
    (0x801b424c, ('jalr', 't9'), ('nop',)),
    (0x801b4428, ('jal', 0x8002e058), ('jal', 'cell_init')),
    (0x801b4444, ('jalr', 't9'), ('nop',)),
    (0x801b4668, ('srl', 'v0', 'a0', 1), ('addu', 'v0', 'zero', 'zero')),
    (0x801b4690, ('srl', 'a0', 'a0', 1), ('addu', 'a0', 'zero', 'zero')),
    # cursor: highlight the field from the start (n = 0), additive blend (the default, subtractive, darkens the text)
    (0x801b31f4, ('addu', 'a1', 'zero', 'zero'), ('addiu', 'a1', 'zero', 1)),
    (0x801b31fc, ('jal', 0x8002e058), ('jal', 'lit')),
    (0x801b3244, ('jal', 0x8002e058), ('jal', 'lit')),
    (0x801b3278, ('jal', 0x8002e058), ('jal', 'lit')),
    (0x801b41b4, ('addiu', 'v0', 'zero', 0xbc), ('addiu', 'v0', 'zero', 0xc0)),     # given name x, clear of its plate
    # label plates (size by byte count: 2 / 4 / more): Family, Given, Name get the 2-kanji plate
    (0x801b4138, ('addiu', 'at', 'zero', 4), ('sltiu', 'at', 'v0', 7)),
    (0x801b413c, ('bne', 'v0', 'at', 0x801b414c), ('beqz', 'at', 0x801b414c)),
    (0x801b4350, ('addiu', 'at', 'zero', 4), ('sltiu', 'at', 'v0', 7)),
    (0x801b4354, ('bne', 'v0', 'at', 0x801b4364), ('beqz', 'at', 0x801b4364)),
    # OK needs one character: 1 byte now, was 2
    (0x801b3bdc, ('slti', 'at', 's2', 2), ('slti', 'at', 's2', 1)),
    (0x801b3be8, ('slti', 'at', 'v0', 2), ('slti', 'at', 'v0', 1)),
    (0x801b3c04, ('slti', 'at', 'v0', 2), ('slti', 'at', 'v0', 1)),
    (0x801b53c0, ('sltiu', 'at', 'v0', 2), ('sltiu', 'at', 'v0', 1)),
]
AREA_SHA1 = '2975f841ae1eb2936724031a34364340e09d28bf'


LABEL_X = [(0x801bfe08, 0x48, 0x38), (0x801bfe10, 0xa4, 0xa0)]  # Family / Given plate x (names at 0x60 / 0xc0)


def apply(ovl):
    """Patch the CMD2 overlay (bytearray, original code in AREAS). Returns bytes of code written."""
    base = progstr.ovl_base(ovl)
    areas = b''.join(bytes(ovl[lo_ - base:hi_ - base]) for lo_, hi_ in AREAS)
    assert hashlib.sha1(areas).hexdigest() == AREA_SHA1, 'CMD2 name entry code: %s' % hashlib.sha1(areas).hexdigest()
    parts = routines()
    lab = {}
    for (start, _), lines in zip(AREAS, parts):
        lab.update(asm.labels(start, lines))

    def res(ln):
        if isinstance(ln, str):
            return ln
        half = {'hi': hi, 'lo': lo}
        return tuple([ln[0]] + [half[x[0]](lab[x[1]]) if isinstance(x, tuple) else
                                lab.get(x, x) if ln[0] in ('j', 'jal', 'b', 'beq', 'bne', 'beqz', 'bnez', 'bgtz') else x
                                for x in ln[1:]])
    used = 0
    for (start, end), lines, tail in zip(AREAS, parts, (b''.join(c.to_bytes(2, 'big') for c in LIST), b'', b'')):
        code = asm.assemble(start, [res(ln) for ln in lines]) + tail
        assert start + len(code) <= end, 'name entry code: %d bytes too long' % (start + len(code) - end)
        ovl[start - base:end - base] = code + bytes(end - start - len(code))
        used += len(code)
    for va, old, new in POKES:
        o = va - base
        assert ovl[o:o + 4] == asm.assemble(va, [old]), hex(va)
        ovl[o:o + 4] = asm.assemble(va, [res(new)])
    for va, old, new in LABEL_X:
        o = va - base
        assert ovl[o:o + 4] == old.to_bytes(4, 'little'), hex(va)
        ovl[o:o + 4] = new.to_bytes(4, 'little')
    return used
