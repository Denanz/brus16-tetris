# Tetris for Brus-16 — semester project
# Platform: https://github.com/true-grue/Brus-16 (MIT, (c) Peter Sovietov)
#
# Build:  py -3 tetris.py   ->  tetris.bin
# Run:    open emu.html in a browser and drag tetris.bin onto the page.
#
# The DSL source of the game is generated below as Python f-strings:
# Python works as a compile-time preprocessor (constants, piece rotation
# tables, bitmap->rectangle font generation), exactly as recommended by
# the Brus-16 documentation.

from brus16 import *

# ---------------------------------------------------------------------------
# Geometry (640x480, 64 rects per frame, no framebuffer)
# ---------------------------------------------------------------------------

CELL = 24                 # pixel size of one field cell
PLAY_RECT_RESERVE = 4     # two each for the active piece and ghost
FIELD_X = 200             # field left edge (10 cells -> 200..440)
FIELD_W = 10              # field width in cells
FIELD_H = 20               # field height in cells
FIELD_W_PX = FIELD_W * CELL   # 240
FIELD_H_PX = FIELD_H * CELL   # 480

# Right panel: HOLD box (top), NEXT box (below), marathon level.
HOLD_BOX = (456, 16, 96, 80)
NEXT_BOX = (456, 120, 96, 80)
PREVIEW_CELL = 16
LEVEL_Y = 240
LEVEL_RIGHT = HOLD_BOX[0] + HOLD_BOX[2]
DIGIT_STEP = 21            # 15 px digit + 6 px gap
LINES_PER_LEVEL = 10
MAX_LEVEL = 99

# ---------------------------------------------------------------------------
# Tetrominoes, exactly as on the reference picture:
# I = cyan, O = red, T = teal, S = orange, Z = green, J = purple, L = pink
# ---------------------------------------------------------------------------

PIECE_ORDER = ['I', 'O', 'T', 'S', 'Z', 'J', 'L']

SHAPES = {
    'I': [(0, 0), (1, 0), (2, 0), (3, 0)],
    'O': [(0, 0), (1, 0), (0, 1), (1, 1)],
    'T': [(0, 0), (1, 0), (2, 0), (1, 1)],
    'S': [(1, 0), (2, 0), (0, 1), (1, 1)],
    'Z': [(0, 0), (1, 0), (1, 1), (2, 1)],
    'J': [(0, 0), (0, 1), (1, 1), (2, 1)],
    'L': [(2, 0), (0, 1), (1, 1), (2, 1)],
}

SPAWN_X = {'I': 3, 'O': 4, 'T': 3, 'S': 3, 'Z': 3, 'J': 3, 'L': 3}

PIECE_RGB = {
    'I': 0x01afee,   # cyan
    'O': 0xff0066,   # red
    'T': 0x01cb99,   # teal
    'S': 0xfdc101,   # orange
    'Z': 0x92d14f,   # green
    'J': 0x7030a2,   # purple
    'L': 0xff67cc,   # pink
}


def rot_cw(cells):
    """Rotate a cell set 90 degrees clockwise, normalized to (0, 0)."""
    maxy = max(y for _, y in cells)
    out = [(maxy - y, x) for x, y in cells]
    minx = min(x for x, _ in out)
    miny = min(y for _, y in out)
    return sorted((x - minx, y - miny) for x, y in out)


# piece_cells[piece * 32 + rot * 8 + i * 2 + (0|1)] = (dx, dy) of cell i
PIECE_CELLS = []
for name in PIECE_ORDER:
    cells = SHAPES[name]
    for _ in range(4):
        for x, y in cells:
            PIECE_CELLS.extend([x, y])
        cells = rot_cw(cells)

SPAWN_X_TAB = [SPAWN_X[name] for name in PIECE_ORDER]

# field value = piece id + 1, 0 = empty; color table indexed by field value
PIECE_COLORS = [0] + [rgb(PIECE_RGB[name]) for name in PIECE_ORDER]

# Wall-kick attempts for rotation: (dx, dy), universal for all pieces.
KICKS = [0, 0, -1, 0, 1, 0, -2, 0, 2, 0, 0, -1, -1, -1, 1, -1]

# ---------------------------------------------------------------------------
# UI colors (RGB565)
# ---------------------------------------------------------------------------

C_BG = rgb(0xffffff)      # white background, as on the reference picture
C_FRAME = rgb(0x8a8a8a)    # gray field frame / boxes
C_INK = rgb(0x202020)     # digits, cleared-row flash
C_GHOST = rgb(0xb4b4b4)   # ghost (landing preview)
C_PAUSE = rgb(0xdadada)   # pause overlay over the field
C_OVER = rgb(0xd02020)    # red frame on game over
C_STACK = rgb(0x647990)   # neutral occupied cells when color is too expensive
C_UNKNOWN = rgb(0xe0e0e0) # region whose occupancy could not fit in the frame

# ---------------------------------------------------------------------------
# Level font: 5x9 bitmaps, auto-converted to few filled rectangles.
# For each glyph both "ink runs" (forward) and "holes in an ink box"
# (inverse) are generated; the cheaper variant is kept, so every digit
# costs at most 3 rectangles out of the 64 available per frame.
# ---------------------------------------------------------------------------

DIGIT_MAPS = [
    ["#####", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", "#####"],  # 0
    [".##..", ".##..", "..#..", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],  # 1
    ["#####", "....#", "....#", "....#", "#####", "#....", "#....", "#....", "#####"],  # 2
    ["#####", "....#", "....#", "....#", "#####", "....#", "....#", "....#", "#####"],  # 3
    ["#...#", "#...#", "#...#", "#...#", "#####", "....#", "....#", "....#", "....#"],  # 4
    ["#####", "#....", "#....", "#....", "#####", "....#", "....#", "....#", "#####"],  # 5
    ["#####", "#....", "#....", "#....", "#####", "#...#", "#...#", "#...#", "#####"],  # 6
    ["#####", "....#", "....#", "....#", "....#", "....#", "....#", "....#", "....#"],  # 7
    ["#####", "#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#", "#####"],  # 8
    ["#####", "#...#", "#...#", "#...#", "#####", "....#", "....#", "....#", "#####"],  # 9
]

UNIT = 3                   # digit pixel = 3 -> glyph 15x27 px


def _row_runs(rows, ch):
    out = []
    for row in rows:
        runs = []
        x = 0
        while x < len(row):
            if row[x] == ch:
                x0 = x
                while x < len(row) and row[x] == ch:
                    x += 1
                runs.append((x0, x))
            else:
                x += 1
        out.append(runs)
    return out


def _merge_runs(row_runs):
    """Merge vertically adjacent runs with identical x-span into rects."""
    rects = []
    prev = {}
    for y, runs in enumerate(row_runs):
        cur = {}
        for x0, x1 in runs:
            key = (x0, x1)
            if key in prev:
                i = prev[key]
                rects[i][3] = y + 1
                cur[key] = i
            else:
                rects.append([x0, x1, y, y + 1])
                cur[key] = len(rects) - 1
        prev = cur
    return rects


def silhouette_rects(cells):
    """Exact rectangle cover of a tetromino, in cell coordinates."""
    cells = set(cells)
    w = max(x for x, _ in cells) + 1
    h = max(y for _, y in cells) + 1
    rows = [''.join('#' if (x, y) in cells else '.' for x in range(w))
            for y in range(h)]
    cols = [''.join(col) for col in zip(*rows)]
    horizontal = [(x0, y0, x1 - x0, y1 - y0)
                  for x0, x1, y0, y1 in _merge_runs(_row_runs(rows, '#'))]
    vertical = [(y0, x0, y1 - y0, x1 - x0)
                for x0, x1, y0, y1 in _merge_runs(_row_runs(cols, '#'))]
    return min(horizontal, vertical, key=len)


SHAPE_RECTS = []             # [count, (x, y, w, h) * 2] for each orientation
PREVIEW_OFFSET = []
for p, name in enumerate(PIECE_ORDER):
    for rotation in range(4):
        start = p * 32 + rotation * 8
        cells = list(zip(PIECE_CELLS[start:start + 8:2],
                         PIECE_CELLS[start + 1:start + 8:2]))
        rects = silhouette_rects(cells)
        assert 1 <= len(rects) <= 2
        SHAPE_RECTS.extend([len(rects), *(v for r in rects for v in r),
                            *([0] * (8 - 4 * len(rects)))])
    w = max(x for x, _ in SHAPES[name]) + 1
    h = max(y for _, y in SHAPES[name]) + 1
    PREVIEW_OFFSET.extend([(HOLD_BOX[2] - w * PREVIEW_CELL) // 2,
                           (HOLD_BOX[3] - h * PREVIEW_CELL) // 2])


def glyph_rects(rows):
    """Return list of (x, y, w, h, kind); kind 0 = ink, 1 = hole (bg)."""
    fwd = _merge_runs(_row_runs(rows, '#'))
    inv = _merge_runs(_row_runs(rows, '.'))
    if len(inv) + 1 < len(fwd):
        rects = [(0, 0, len(rows[0]), len(rows), 0)]
        rects += [(x0, y0, x1 - x0, y1 - y0, 1) for x0, x1, y0, y1 in inv]
    else:
        rects = [(x0, y0, x1 - x0, y1 - y0, 0) for x0, x1, y0, y1 in fwd]
    return rects


FONT = []                  # 10 digits x 16 words: [count, (x,y,w,h,kind) * 3]
for rows in DIGIT_MAPS:
    rects = glyph_rects(rows)
    assert len(rects) <= 3
    entry = [len(rects)]
    for x, y, w, h, kind in rects:
        entry.extend([x * UNIT, y * UNIT, w * UNIT, h * UNIT, kind])
    while len(entry) < 16:
        entry.append(0)
    FONT.extend(entry[:16])

# ---------------------------------------------------------------------------
# Sound effects (additive synth: step = frequency, amp = volume,
# decay = fade-out factor; amp must be cleared on the next frame)
# ---------------------------------------------------------------------------

S_MOVE = (get_freq(350), get_vol(0.10), get_decay(0.04))
S_ROT = (get_freq(550), get_vol(0.10), get_decay(0.06))
S_DROP = (get_freq(130), get_vol(0.22), get_decay(0.09))
S_LOCK = (get_freq(200), get_vol(0.14), get_decay(0.07))
S_HOLD = (get_freq(700), get_vol(0.10), get_decay(0.05))
S_CA = (get_freq(392), get_vol(0.16), get_decay(0.30))
S_CB = (get_freq(523), get_vol(0.16), get_decay(0.35))
S_CC = (get_freq(659), get_vol(0.18), get_decay(0.50))
S_CD = (get_freq(784), get_vol(0.18), get_decay(0.60))
S_LEVEL = (get_freq(880), get_vol(0.18), get_decay(0.50))
S_PAUSE = (get_freq(300), get_vol(0.10), get_decay(0.05))
S_OVER1 = (get_freq(220), get_vol(0.24), get_decay(1.00))
S_OVER2 = (get_freq(165), get_vol(0.20), get_decay(1.30))

# ---------------------------------------------------------------------------
# DSL source of the game.  Brus-16 DSL rules: no `and`/`or`/`not`, no
# `for`, no `%`, no ternary; bitwise `&`/`|` on 0/1 comparisons instead.
# ---------------------------------------------------------------------------

MAIN = f'''
def main():
    init()
    while true:
        frames += 1
        seed = (seed + 7) & 32767
        sfx_quiet()
        tick()
        cache_keys()
        render()
        wait()

def init():
    state = 0
    paused = 0
    start_bag()

def tick():
    if state != 2:
        if pressed({KEY_D}) != 0:
            paused = 1 - paused
            play_pause()
    if paused != 0:
        return
    if state == 0:
        update_playing()
    elif state == 1:
        flash_tick()
    else:
        update_over()
'''

LOGIC = f'''
def update_playing():
    if pressed({KEY_UP}) != 0:
        hard_drop()
    if state != 0:
        return
    if pressed({KEY_LEFT}) != 0:
        das_dir = -1
        das_timer = 0
        das_sub = 0
        if try_move(-1, 0) != 0:
            play_move()
    if pressed({KEY_RIGHT}) != 0:
        das_dir = 1
        das_timer = 0
        das_sub = 0
        if try_move(1, 0) != 0:
            play_move()
    if state != 0:
        return
    left = peek({KEY_MEM + KEY_LEFT})
    right = peek({KEY_MEM + KEY_RIGHT})
    if (left != 0) & (right != 0):
        das_dir = 0
    elif ((das_dir == -1) & (left != 0)) | ((das_dir == 1) & (right != 0)):
        das_timer += 1
        if das_timer > 10:
            das_sub += 1
            if das_sub >= 3:
                das_sub = 0
                if try_move(das_dir, 0) != 0:
                    play_move()
    else:
        das_dir = 0
    if pressed({KEY_A}) != 0:
        _ = try_rotate(3)
    if pressed({KEY_B}) != 0:
        _ = try_rotate(1)
    if pressed({KEY_C}) != 0:
        do_hold()
    if state != 0:
        return
    down = peek({KEY_MEM + KEY_DOWN})
    if down != 0:
        if pressed({KEY_DOWN}) != 0:
            soft_timer = 0
            soft_step()
        else:
            soft_timer += 1
            if soft_timer >= 2:
                soft_timer = 0
                soft_step()
    if state != 0:
        return
    drop_timer += 1
    if drop_timer >= drop_interval:
        drop_timer = 0
        if try_move(0, 1) == 0:
            lock_piece()
            if state == 0:
                check_lines()

def soft_step():
    if try_move(0, 1) != 0:
        drop_timer = 0
    else:
        lock_piece()
        if state == 0:
            check_lines()

def hard_drop():
    while collides(cur_x, cur_y + 1, cur_rot) == 0:
        cur_y += 1
    play_drop()
    lock_piece()
    if state == 0:
        check_lines()

def do_hold():
    if hold_used != 0:
        return
    hold_used = 1
    play_hold()
    if hold_piece < 0:
        hold_piece = cur_piece
        spawn()
    else:
        t = hold_piece
        hold_piece = cur_piece
        cur_piece = t
        cur_rot = 0
        cur_x = spawn_x[cur_piece]
        cur_y = 0
        drop_timer = 0
        soft_timer = 0
        if collides(cur_x, 0, 0) != 0:
            state = 2
            play_over()

def spawn():
    cur_piece = next_piece
    next_piece = bag_next()
    cur_rot = 0
    cur_x = spawn_x[cur_piece]
    cur_y = 0
    drop_timer = 0
    soft_timer = 0
    if collides(cur_x, 0, 0) != 0:
        state = 2
        play_over()

def collides(px, py, rot):
    i = 0
    while i < 4:
        base = cur_piece * 32 + rot * 8 + i * 2
        cx = px + piece_cells[base]
        cy = py + piece_cells[base + 1]
        if cx < 0:
            return 1
        if cx > 9:
            return 1
        if cy > 19:
            return 1
        if cy >= 0:
            if field[cy * 10 + cx] != 0:
                return 1
        i += 1
    return 0

def try_move(dx, dy):
    if collides(cur_x + dx, cur_y + dy, cur_rot) == 0:
        cur_x += dx
        cur_y += dy
        return 1
    return 0

def try_rotate(turn):
    r2 = (cur_rot + turn) & 3
    i = 0
    while i < 8:
        kx = kicks[i * 2]
        ky = kicks[i * 2 + 1]
        if collides(cur_x + kx, cur_y + ky, r2) == 0:
            cur_rot = r2
            cur_x += kx
            cur_y += ky
            play_rotate()
            return 1
        i += 1
    return 0

def lock_piece():
    i = 0
    while i < 4:
        base = cur_piece * 32 + cur_rot * 8 + i * 2
        if cur_y + piece_cells[base + 1] < 0:
            state = 2
            play_over()
            return
        i += 1
    play_lock()
    i = 0
    while i < 4:
        base = cur_piece * 32 + cur_rot * 8 + i * 2
        cx = cur_x + piece_cells[base]
        cy = cur_y + piece_cells[base + 1]
        field[cy * {FIELD_W} + cx] = cur_piece + 1
        i += 1
    hold_used = 0

def check_lines():
    n = 0
    y = 0
    while y < 20:
        full = 1
        x = 0
        while x < 10:
            if field[y * 10 + x] == 0:
                full = 0
                break
            x += 1
        if full != 0:
            if n < 4:
                clearing[n] = y
                n += 1
        y += 1
    clear_count = n
    if n > 0:
        state = 1
        flash_timer = 14
        play_clear(n)
    else:
        spawn()

def flash_tick():
    flash_timer -= 1
    if flash_timer <= 0:
        compact()
        advance_marathon()
        state = 0
        spawn()

def compact():
    write = 19
    read = 19
    while read >= 0:
        if row_is_clearing(read) != 0:
            read -= 1
        else:
            if write != read:
                x = 0
                while x < 10:
                    field[write * 10 + x] = field[read * 10 + x]
                    x += 1
            write -= 1
            read -= 1
    while write >= 0:
        x = 0
        while x < 10:
            field[write * 10 + x] = 0
            x += 1
        write -= 1

def row_is_clearing(y):
    i = 0
    while i < 4:
        if (i < clear_count) & (clearing[i] == y):
            return 1
        i += 1
    return 0

def advance_marathon():
    if level == {MAX_LEVEL}:
        return
    level_lines += clear_count
    if level_lines >= {LINES_PER_LEVEL}:
        level_lines -= {LINES_PER_LEVEL}
        level += 1
        play_level()
        drop_interval = 53 - level * 3
        if drop_interval < 4:
            drop_interval = 4

def bag_next():
    if bag_pos == 7:
        shuffle_bag()
    p = bag[bag_pos]
    bag_pos += 1
    return p

def shuffle_bag():
    i = 6
    while i > 0:
        r = rand() >> 12
        while r > i:
            r = rand() >> 12
        t = bag[i]
        bag[i] = bag[r]
        bag[r] = t
        i -= 1
    bag_pos = 0

def start_bag():
    shuffle_bag()
    # Keep a real seven-piece bag, but never open two games in a row
    # with the same tetromino.
    if bag[0] == last_opening:
        r = rand() >> 12
        while (r == 0) | (r > 6):
            r = rand() >> 12
        bag[0] = bag[r]
        bag[r] = last_opening
    last_opening = bag[0]
    next_piece = bag_next()
    spawn()

def rand():
    seed = (seed * 25173 + 13849) & 32767
    return seed

def update_over():
    if pressed({KEY_A}) != 0:
        reset_game()

def reset_game():
    i = 0
    while i < 200:
        field[i] = 0
        i += 1
    level_lines = 0
    level = 1
    drop_interval = 50
    hold_piece = -1
    hold_used = 0
    state = 0
    paused = 0
    flash_timer = 0
    clear_count = 0
    start_bag()

def pressed(k):
    return peek({KEY_MEM} + k) & (key_cache[k] == 0)

def cache_keys():
    i = 0
    while i < 16:
        key_cache[i] = peek({KEY_MEM} + i)
        i += 1
'''

RENDER = f'''
def emit(n, x, y, w, h, color):
    if n >= {RECT_NUM}:
        return n
    a = {RECT_MEM} + n * 6
    poke(a, 0)
    poke(a + 1, x)
    poke(a + 2, y)
    poke(a + 3, w)
    poke(a + 4, h)
    poke(a + 5, color)
    return n + 1

def render():
    n = emit(0, 0, 0, {SCREEN_W}, {SCREEN_H}, {C_BG})
    poke({RECT_MEM}, 1)
    if paused != 0:
        n = render_paused(n)
    else:
        fc = {C_FRAME}
        if state == 2:
            fc = {C_OVER}
        n = emit(n, {FIELD_X - 4}, 0, {FIELD_W_PX + 8}, {SCREEN_H}, fc)
        n = emit(n, {FIELD_X}, 0, {FIELD_W_PX}, {SCREEN_H}, {C_BG})
        n = render_level(n)
        n = render_hold(n)
        n = render_next(n)
        reserve = 0
        flash = 0
        if state == 0:
            reserve = {PLAY_RECT_RESERVE}
        elif (state == 1) & (flash_timer > 7):
            flash = 1
            reserve = clear_count
        n = render_stack(n, {RECT_NUM} - n - reserve)
        if flash != 0:
            i = 0
            while i < clear_count:
                n = emit(n, {FIELD_X}, clearing[i] * {CELL}, {FIELD_W_PX}, {CELL}, {C_INK})
                i += 1
        if state == 0:
            n = render_ghost(n)
            n = render_piece(n)
    while n < {RECT_NUM}:
        a = {RECT_MEM} + n * 6
        poke(a, 0)
        poke(a + 1, 0)
        poke(a + 2, 0)
        poke(a + 3, 0)
        poke(a + 4, 0)
        poke(a + 5, 0)
        n += 1

def render_paused(n):
    n = emit(n, {FIELD_X - 4}, 0, {FIELD_W_PX + 8}, {SCREEN_H}, {C_FRAME})
    n = emit(n, {FIELD_X}, 0, {FIELD_W_PX}, {SCREEN_H}, {C_PAUSE})
    n = emit(n, 296, 214, 14, 52, {C_INK})
    n = emit(n, 330, 214, 14, 52, {C_INK})
    n = render_hold(n)
    n = render_next(n)
    n = render_level(n)
    return n

def refresh_stack():
    changed = 0
    i = 0
    while i < {FIELD_W * FIELD_H}:
        c = field[i]
        if cached_field[i] != c:
            changed = 1
            cached_field[i] = c
        i += 1
    if changed != 0:
        plan_count[0] = build_plan(0, 0, 0)
        plan_count[1] = build_plan(1, 1, 0)
        plan_count[2] = build_plan(2, 0, 1)
        plan_count[3] = build_plan(3, 1, 1)

def build_plan(plan, axis, mask):
    # Scan either rows or columns. A run may extend the matching run from
    # the preceding line. The plan stores scan coordinates (u, v, w, h).
    u_max = {FIELD_W}
    v_max = {FIELD_H}
    u_step = 1
    v_step = {FIELD_W}
    if axis != 0:
        u_max = {FIELD_H}
        v_max = {FIELD_W}
        u_step = {FIELD_W}
        v_step = 1
    u = 0
    while u < u_max:
        prev_line[u] = -2
        u += 1
    addr = plans + plan * {FIELD_W * FIELD_H * 5}
    v = 0
    count = 0
    while v < v_max:
        u = 0
        while u < u_max:
            pos = v * v_step + u * u_step
            c = cached_field[pos]
            if c == 0:
                u += 1
            else:
                end = u + 1
                uniform = c
                while end < u_max:
                    nxt = cached_field[v * v_step + end * u_step]
                    if (nxt == 0) | ((mask == 0) & (nxt != c)):
                        break
                    if nxt != c:
                        uniform = 0
                    end += 1
                extent = end - u
                prev = prev_rect[u]
                extend = 0
                if prev_line[u] == v - 1:
                    if peek(prev + 2) == extent:
                        if (mask != 0) | (peek(prev + 4) == c):
                            extend = 1
                if extend != 0:
                    poke(prev + 3, peek(prev + 3) + 1)
                    if peek(prev + 4) != uniform:
                        poke(prev + 4, 0)
                else:
                    poke(addr, u)
                    poke(addr + 1, v)
                    poke(addr + 2, extent)
                    poke(addr + 3, 1)
                    poke(addr + 4, uniform)
                    prev_rect[u] = addr
                    addr += 5
                    count += 1
                prev_line[u] = v
                u = end
        v += 1
    return count

def draw_plan(n, plan, limit, cutoff, mode):
    # mode 0: exact; 1: occupancy base; 2: restore color on a mixed region.
    i = 0
    addr = plans + plan * {FIELD_W * FIELD_H * 5}
    while (i < plan_count[plan]) & (n < limit):
        x = peek(addr)
        y = peek(addr + 1)
        w = peek(addr + 2)
        h = peek(addr + 3)
        if (plan & 1) != 0:
            x = peek(addr + 1)
            y = peek(addr)
            w = peek(addr + 3)
            h = peek(addr + 2)
        c = peek(addr + 4)
        if y < cutoff:
            if y + h > cutoff:
                h = cutoff - y
            col = {C_STACK}
            if c != 0:
                col = piece_colors[c]
            draw = 1
            if mode == 1:
                mark_neutral(x, y, w, h, c == 0)
            elif mode == 2:
                draw = overlay_needed(x, y, w, h)
            if draw != 0:
                n = emit(n, {FIELD_X} + x * {CELL}, y * {CELL}, w * {CELL}, h * {CELL}, col)
        i += 1
        addr += 5
    return n

def mark_neutral(x, y, w, h, value):
    yy = y
    while yy < y + h:
        xx = x
        while xx < x + w:
            neutral_cells[yy * {FIELD_W} + xx] = value
            xx += 1
        yy += 1

def overlay_needed(x, y, w, h):
    yy = y
    while yy < y + h:
        xx = x
        while xx < x + w:
            if neutral_cells[yy * {FIELD_W} + xx] != 0:
                return 1
            xx += 1
        yy += 1
    return 0

def render_stack(n, budget):
    refresh_stack()
    limit = n + budget
    exact = 0
    if plan_count[1] < plan_count[0]:
        exact = 1
    if plan_count[exact] <= budget:
        return draw_plan(n, exact, limit, {FIELD_H}, 0)
    mask = 2
    if plan_count[3] < plan_count[2]:
        mask = 3
    if plan_count[mask] <= budget:
        n = draw_plan(n, mask, limit, {FIELD_H}, 1)
        return draw_plan(n, 0, limit, {FIELD_H}, 2)
    # Pathological board: reserve one slot for an explicit unknown band.
    # The horizontal plan is sorted by top edge. Stop before the first
    # row that cannot be represented in full, clipping earlier runs too.
    addr = plans + {2 * FIELD_W * FIELD_H * 5}
    cutoff = peek(addr + (budget - 1) * 5 + 1)
    n = emit(n, {FIELD_X}, cutoff * {CELL}, {FIELD_W_PX}, ({FIELD_H} - cutoff) * {CELL}, {C_UNKNOWN})
    n = draw_plan(n, 2, limit, cutoff, 1)
    return draw_plan(n, 0, limit, cutoff, 2)

def render_piece(n):
    col = piece_colors[cur_piece + 1]
    return draw_shape(n, cur_piece * 4 + cur_rot, {FIELD_X} + cur_x * {CELL}, cur_y * {CELL}, {CELL}, col)

def render_ghost(n):
    gy = cur_y
    while collides(cur_x, gy + 1, cur_rot) == 0:
        gy += 1
    if gy == cur_y:
        return n
    return draw_shape(n, cur_piece * 4 + cur_rot, {FIELD_X} + cur_x * {CELL}, gy * {CELL}, {CELL}, {C_GHOST})

def render_hold(n):
    n = emit(n, {HOLD_BOX[0]}, {HOLD_BOX[1]}, {HOLD_BOX[2]}, {HOLD_BOX[3]}, {C_FRAME})
    n = emit(n, 462, 22, 84, 68, {C_BG})
    if hold_piece >= 0:
        n = draw_preview(n, hold_piece, {HOLD_BOX[0]}, {HOLD_BOX[1]})
    return n

def render_next(n):
    n = emit(n, {NEXT_BOX[0]}, {NEXT_BOX[1]}, {NEXT_BOX[2]}, {NEXT_BOX[3]}, {C_FRAME})
    n = emit(n, 462, 126, 84, 68, {C_BG})
    n = draw_preview(n, next_piece, {NEXT_BOX[0]}, {NEXT_BOX[1]})
    return n

def draw_preview(n, p, px, py):
    return draw_shape(n, p * 4, px + preview_offset[p * 2], py + preview_offset[p * 2 + 1], {PREVIEW_CELL}, piece_colors[p + 1])

def draw_shape(n, shape, px, py, size, col):
    addr = shape_rects + shape * 9
    count = peek(addr)
    addr += 1
    i = 0
    while i < count:
        x = px + peek(addr) * size
        y = py + peek(addr + 1) * size
        w = peek(addr + 2) * size
        h = peek(addr + 3) * size
        if y < 0:
            h += y
            y = 0
        if h > 0:
            n = emit(n, x, y, w, h, col)
        addr += 4
        i += 1
    return n

def render_level(n):
    # Small LV label; the level number aligns with the preview boxes.
    n = emit(n, 462, {LEVEL_Y + 6}, 3, 15, {C_INK})
    n = emit(n, 465, {LEVEL_Y + 18}, 6, 3, {C_INK})
    n = emit(n, 474, {LEVEL_Y + 6}, 3, 12, {C_INK})
    n = emit(n, 480, {LEVEL_Y + 6}, 3, 12, {C_INK})
    n = emit(n, 477, {LEVEL_Y + 18}, 3, 3, {C_INK})
    tens = 0
    ones = level
    while ones >= 10:
        tens += 1
        ones -= 10
    if tens != 0:
        n = draw_digit(n, tens, {LEVEL_RIGHT - 15 - DIGIT_STEP})
    return draw_digit(n, ones, {LEVEL_RIGHT - 15})

def draw_digit(n, d, sx):
    base = font + d * 16
    cnt = peek(base)
    j = 0
    while j < cnt:
        k = base + 1 + j * 5
        col = {C_INK}
        if peek(k + 4) != 0:
            col = {C_BG}
        n = emit(n, sx + peek(k), {LEVEL_Y} + peek(k + 1), peek(k + 2), peek(k + 3), col)
        j += 1
    return n
'''

SFX = f'''
def sfx_quiet():
    i = 0
    while i < 6:
        poke({OSC_MEM} + i * {OSC_SIZE} + {OSC_AMP}, 0)
        i += 1

def play_note(i, step, amp, decay):
    poke({OSC_MEM} + i * {OSC_SIZE} + {OSC_STEP}, step)
    poke({OSC_MEM} + i * {OSC_SIZE} + {OSC_AMP}, amp)
    poke({OSC_MEM} + i * {OSC_SIZE} + {OSC_DECAY}, decay)

def play_move():
    play_note(0, {S_MOVE[0]}, {S_MOVE[1]}, {S_MOVE[2]})

def play_rotate():
    play_note(0, {S_ROT[0]}, {S_ROT[1]}, {S_ROT[2]})

def play_drop():
    play_note(0, {S_DROP[0]}, {S_DROP[1]}, {S_DROP[2]})

def play_lock():
    play_note(1, {S_LOCK[0]}, {S_LOCK[1]}, {S_LOCK[2]})

def play_hold():
    play_note(0, {S_HOLD[0]}, {S_HOLD[1]}, {S_HOLD[2]})

def play_pause():
    play_note(0, {S_PAUSE[0]}, {S_PAUSE[1]}, {S_PAUSE[2]})

def play_level():
    play_note(4, {S_LEVEL[0]}, {S_LEVEL[1]}, {S_LEVEL[2]})

def play_over():
    play_note(0, {S_OVER1[0]}, {S_OVER1[1]}, {S_OVER1[2]})
    play_note(1, {S_OVER2[0]}, {S_OVER2[1]}, {S_OVER2[2]})

def play_clear(n):
    play_note(2, {S_CA[0]}, {S_CA[1]}, {S_CA[2]})
    play_note(3, {S_CB[0]}, {S_CB[1]}, {S_CB[2]})
    if n >= 4:
        play_note(4, {S_CC[0]}, {S_CC[1]}, {S_CC[2]})
        play_note(5, {S_CD[0]}, {S_CD[1]}, {S_CD[2]})
'''

FIELDS = f'''
true = 1

frames = 0
state = 0
paused = 0
seed = 12345

bag = [0, 1, 2, 3, 4, 5, 6]
bag_pos = 7
last_opening = -1

cur_piece = 0
cur_rot = 0
cur_x = 3
cur_y = 0
next_piece = 0
hold_piece = -1
hold_used = 0

drop_timer = 0
drop_interval = 50
soft_timer = 0
das_dir = 0
das_timer = 0
das_sub = 0

level_lines = 0
level = 1
flash_timer = 0
clearing = [-1, -1, -1, -1]
clear_count = 0

key_cache = {[0] * 16}
field = {[0] * (FIELD_W * FIELD_H)}
cached_field = {[0] * (FIELD_W * FIELD_H)}
neutral_cells = {[0] * (FIELD_W * FIELD_H)}
plans = {[0] * (4 * FIELD_W * FIELD_H * 5)}
plan_count = {[0] * 4}
prev_rect = {[0] * max(FIELD_W, FIELD_H)}
prev_line = {[0] * max(FIELD_W, FIELD_H)}

piece_colors = {PIECE_COLORS}
spawn_x = {SPAWN_X_TAB}
piece_cells = {PIECE_CELLS}
shape_rects = {SHAPE_RECTS}
preview_offset = {PREVIEW_OFFSET}
kicks = {KICKS}
font = {FONT}
'''

SOURCE = MAIN + LOGIC + RENDER + SFX + FIELDS


def build():
    """Translate and assemble the game; returns (labels, code, data, asm)."""
    from tools.brus16_dsl import translate
    from tools.brus16_asm import assemble
    asm = translate(SOURCE)
    labels, code, data = assemble(asm)
    if len(code) > CODE_SIZE:
        raise AssertionError(f'code too big: {len(code)}')
    if len(data) > SYSTEM_MEM - 256:
        raise AssertionError(f'not enough data space for call frames: {len(data)}')
    return labels, code, data, asm


def debug_font():
    """Rasterize generated digit glyphs to ASCII (sanity check)."""
    for d, rows in enumerate(DIGIT_MAPS):
        grid = [['.'] * 5 for _ in range(9)]
        base = d * 16
        cnt = FONT[base]
        print(f'digit {d}: {cnt} rects')
        for j in range(cnt):
            k = base + 1 + j * 5
            x, y, w, h = FONT[k] // UNIT, FONT[k + 1] // UNIT, FONT[k + 2] // UNIT, FONT[k + 3] // UNIT
            ch = '#' if FONT[k + 4] == 0 else 'o'
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    grid[yy][xx] = ch
        for line in grid:
            print(''.join(line))
        print()


if __name__ == '__main__':
    labels, code, data, asm = build()
    print(f'code: {len(code)}  data: {len(data)}')
    save('tetris.bin', code, data)
    print('saved tetris.bin')
