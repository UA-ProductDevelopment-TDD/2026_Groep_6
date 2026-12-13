"""Chameleon walk for Bittle (2026 Groep 6): makes the firmware gaits chmF and chmL.

    python app/tools/chameleon_gait.py path/to/InstinctBittleESP.h    replace chmF / chmL in that file
    python app/tools/chameleon_gait.py                                  print the two C arrays

One leg at a time in a diagonal sequence (left front, right back, right front, left back), so three feet are always down.
Each step: lift high, hover (the body freezes), reach forward, put the foot down slowly. The body rocks back while a
front foot is up and forward while a back foot is up: that weight shift keeps Bittle upright on three feet.
Angles are OpenCat servo degrees for servos 8-15 (shoulders LF RF RB LB, knees LF RF RB LB). A smaller shoulder angle
swings the foot forward; a smaller knee angle folds the leg and lifts the foot. A gait can have at most 127 frames.
After changing it, regenerate app/petoi_skills.json with import_petoi_skills.py (see the developer guide).
"""
import math
import re
import sys
from pathlib import Path

LEGS = ['LF', 'RF', 'RB', 'LB']           # servo order 8, 9, 10, 11 (+4 for knees)
ORDER = ['LF', 'RB', 'RF', 'LB']          # diagonal sequence, like a chameleon
CENTER = {'LF': 42, 'RF': 42, 'RB': 48, 'LB': 48}
FRONT_MOST = {'LF': 14, 'RF': 14, 'RB': 22, 'LB': 22}


def smooth(x):
    x = max(0., min(1., x))
    return x * x * (3 - 2 * x)


def generate(stride=18, lift=40, rock=6, scale=None, quarter=31,
             phases=(6, 10, 9, 6), hover_reach=.35, knee_slope=.45, crouch=0):
    """stride: shoulder sweep half-range (deg); lift: knee fold when up; rock: fore-aft body sway (deg);
    scale: per-leg stride factor (turning); phases: frames for lift, hover, reach, place (sum = quarter)."""
    scale = scale or {}
    lift_n, hover_n, reach_n, place_n = phases
    assert sum(phases) == quarter
    n = 4 * quarter
    moving = [k for k in range(quarter) if not lift_n <= k < lift_n + hover_n]   # stance legs advance in these frames
    stance_steps = 3 * len(moving)
    frames = []
    for f in range(n):
        q, k = divmod(f, quarter)
        # Weight-shifting rock: lean back while a front foot is up, forward while a back foot is up.
        # The legs alternate front, back, front, back, so this is one slow sway every two steps.
        rock_off = -rock * math.cos(math.pi * (f - lift_n - hover_n / 2) / quarter)
        row_s, row_k = [], []
        for leg in LEGS:
            R = stride * scale.get(leg, 1.)
            lq = ORDER.index(leg)
            up = 0.
            if q == lq:  # this leg swings
                if k < lift_n:
                    u, up = 1., smooth((k + 1) / lift_n)
                elif k < lift_n + hover_n:
                    u, up = 1 - (1 - hover_reach) * smooth((k - lift_n + 1) / hover_n), 1.
                elif k < lift_n + hover_n + reach_n:
                    u, up = hover_reach - (hover_reach + 1) * smooth((k - lift_n - hover_n + 1) / reach_n), 1.
                else:
                    u, up = -1., 1 - smooth((k - lift_n - hover_n - reach_n + 1) / place_n)
            else:        # stance: from front (-1) to back (+1), only during moving frames
                done = 0
                for qq in range(1, 4):
                    cq = (lq + qq) % 4
                    if cq == q:
                        done += sum(1 for m in moving if m <= k)
                        break
                    done += len(moving)
                u = -1 + 2 * done / stance_steps
            shoulder = CENTER[leg] + u * R + rock_off
            knee = knee_slope * (shoulder - FRONT_MOST[leg]) + crouch - up * lift
            row_s.append(round(shoulder)); row_k.append(round(knee))
        frames.append(row_s + row_k)
    return frames


def skill_entry(frames):
    return {'roll': 0, 'pitch': 0, 'ratio': 1, 'type': 'gait', 'servos': list(range(8, 16)), 'frames': frames}


# Settings chosen in the Bittle Studio physics simulation (stable at 20 and 40 ms per frame).
FORWARD = dict(stride=16, lift=35, rock=9, crouch=13, hover_reach=.35)
LEFT = dict(stride=16, lift=25, rock=6, crouch=13, hover_reach=.35, scale={'LF': .1, 'LB': .1, 'RF': 1.25, 'RB': 1.25})


def c_array(name, frames):
    rows = '\n'.join('  ' + ', '.join(f'{v:3d}' for v in row) + ',' for row in frames)
    return f'const int8_t {name}[] PROGMEM = {{ \n{len(frames)}, 0, 0, 1,\n{rows}\n}};\n'


def main():
    arrays = c_array('chmF', generate(**FORWARD)) + c_array('chmL', generate(**LEFT))
    if len(sys.argv) < 2:
        print(arrays)
        return
    path = Path(sys.argv[1])
    raw = path.read_bytes().decode('utf-8')
    crlf = '\r\n' in raw
    text = raw.replace('\r\n', '\n')
    pattern = r'const int8_t chmF\[\] PROGMEM = \{.*?\};\nconst int8_t chmL\[\] PROGMEM = \{.*?\};\n'
    if not re.search(pattern, text, re.S):
        raise SystemExit(f'{path}: chmF / chmL not found. Add them once by hand (see the developer guide).')
    text = re.sub(pattern, lambda m: arrays, text, count=1, flags=re.S)
    path.write_bytes((text.replace('\n', '\r\n') if crlf else text).encode('utf-8'))
    print(f'chmF and chmL updated in {path}')


if __name__ == '__main__':
    main()
