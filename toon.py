"""Tiny 2D vector cartoon engine (original characters, flat colours, thick outlines)."""
import math
import random

W, H = 1280, 720
INK = "#2a160c"

# ------------------------------------------------------------------ background
def _trees(seed, n, y, size, colors, trunk):
    rnd = random.Random(seed)
    items = []
    for i in range(n):
        items.append((i * 1800 / n + rnd.uniform(-60, 60), size * rnd.uniform(0.8, 1.25), rnd.choice(colors)))
    return items


FAR = _trees(1, 14, 470, 150, ["#1d6f72", "#22807a", "#1a6468"], "#17504f")
MID = _trees(2, 8, 560, 230, ["#2f9b4b", "#38ad52", "#2a8c45"], "#6b3e2a")
BUSH = _trees(3, 12, 690, 90, ["#35b04f", "#2b9a45", "#43c25a"], "#000")


def _wrap(x, pan, f, period=1800):
    return ((x - pan * f + 400) % period) - 400


def background(pan, t):
    s = []
    s.append('<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5fd6f5"/><stop offset="1" stop-color="#d2f7ff"/></linearGradient>'
             '<linearGradient id="grd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#58cc50"/><stop offset="1" stop-color="#2c9a3c"/></linearGradient>'
             '<linearGradient id="path" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e8c06a"/><stop offset="1" stop-color="#c58d3d"/></linearGradient></defs>')
    s.append('<rect x="-2500" y="-1500" width="6500" height="2400" fill="url(#sky)"/>')
    for cx, cy, r in [(200, 110, 1), (720, 70, 1.3), (1100, 150, 0.9)]:
        x = ((cx + t * 6) % 1700) - 200
        s.append(f'<g fill="#fff" opacity=".85"><ellipse cx="{x}" cy="{cy}" rx="{90*r}" ry="{26*r}"/><ellipse cx="{x+50*r}" cy="{cy-18*r}" rx="{55*r}" ry="{26*r}"/><ellipse cx="{x-48*r}" cy="{cy-10*r}" rx="{48*r}" ry="{22*r}"/></g>')
    # mountains
    s.append('<path d="M-1500,470 L-1200,300 L-900,470 L-600,330 L-250,470 L50,290 L380,470 L700,320 L1000,470 L1350,300 L1700,470 L2300,330 L3000,470 Z" fill="#7cc4d4"/>')
    s.append('<path d="M-1500,480 L-1000,380 L-500,480 L0,370 L500,480 L1000,385 L1500,480 L2100,380 L3000,480 Z" fill="#6fb9a6"/>')
    # far forest
    for x, sz, col in FAR:
        xx = _wrap(x, pan, 0.15)
        s.append(f'<g transform="translate({xx} 480)"><rect x="-10" y="-30" width="20" height="40" fill="#17504f"/><path d="M0,-{sz} Q{sz*0.55},-{sz*0.35} {sz*0.5},-20 L-{sz*0.5},-20 Q-{sz*0.55},-{sz*0.35} 0,-{sz} Z" fill="{col}"/></g>')
    s.append('<rect x="-2500" y="470" width="6500" height="400" fill="url(#grd)"/>')
    # mid trees
    for x, sz, col in MID:
        xx = _wrap(x, pan, 0.5)
        s.append(f'<g transform="translate({xx} 560)" stroke="{INK}" stroke-width="4" stroke-linejoin="round">'
                 f'<path d="M-{sz*0.09},0 Q-{sz*0.05},-{sz*0.5} -{sz*0.07},-{sz*0.8} L{sz*0.07},-{sz*0.8} Q{sz*0.05},-{sz*0.5} {sz*0.09},0 Z" fill="#7a4a30"/>'
                 f'<circle cx="0" cy="-{sz*0.95}" r="{sz*0.36}" fill="{col}"/><circle cx="-{sz*0.3}" cy="-{sz*0.78}" r="{sz*0.28}" fill="{col}"/>'
                 f'<circle cx="{sz*0.3}" cy="-{sz*0.78}" r="{sz*0.28}" fill="{col}"/></g>')
    # path
    s.append('<path d="M-2500,610 Q-600,560 640,590 Q1900,620 3800,570 L3800,780 L-2500,780 Z" fill="url(#path)" stroke="#a8742f" stroke-width="3"/>')
    rnd = random.Random(9)
    for i in range(16):
        x = _wrap(i * 112 + rnd.uniform(-30, 30), pan, 1.0, 1800)
        y = 640 + rnd.uniform(0, 70)
        s.append(f'<ellipse cx="{x}" cy="{y}" rx="{rnd.uniform(7,16)}" ry="{rnd.uniform(4,8)}" fill="#b07a33" opacity=".7"/>')
    # near bushes + flowers
    for i, (x, sz, col) in enumerate(BUSH):
        xx = _wrap(x, pan, 1.15)
        s.append(f'<g transform="translate({xx} 700)" stroke="{INK}" stroke-width="3"><ellipse cx="0" cy="0" rx="{sz}" ry="{sz*0.55}" fill="{col}"/>'
                 f'<circle cx="-{sz*0.3}" cy="-{sz*0.3}" r="7" fill="#ff5c8a"/><circle cx="{sz*0.25}" cy="-{sz*0.2}" r="7" fill="#ffd23f"/></g>')
    return "".join(s)


# ------------------------------------------------------------------ character
SKIN, SKIN_D = "#d9955a", "#a8683a"
KURTA, GOLD = "#d92b2b", "#f2c230"


def mouth(shape):
    if shape == 0:  # closed
        return f'<path d="M-17,0 Q0,9 17,0" fill="none" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>'
    if shape == 1:  # small
        return f'<ellipse cx="0" cy="2" rx="11" ry="6" fill="#7a1f1f" stroke="{INK}" stroke-width="3"/>'
    if shape == 2:  # round "o"
        return f'<ellipse cx="0" cy="5" rx="11" ry="14" fill="#7a1f1f" stroke="{INK}" stroke-width="3"/><ellipse cx="0" cy="12" rx="7" ry="5" fill="#e0606a"/>'
    # wide
    return (f'<path d="M-22,-2 Q0,-6 22,-2 Q20,24 0,26 Q-20,24 -22,-2 Z" fill="#7a1f1f" stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>'
            f'<path d="M-19,0 Q0,-3 19,0 L17,7 Q0,4 -17,7 Z" fill="#fff"/><ellipse cx="0" cy="19" rx="11" ry="6" fill="#e0606a"/>')


def chotu(x, y, scale=1.0, shape=0, blink=False, bob=0.0, phase=0.0, walk=True, point=False, look=(0.0, 0.0)):
    """Original hero 'Chotu'. x,y = ground point between the feet."""
    sw = f'stroke="{INK}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"'
    sp = math.sin(phase) if walk else 0.0
    lift_l, lift_r = max(0, sp) * 16, max(0, -sp) * 16
    g = [f'<g transform="translate({x} {y}) scale({scale})">']
    g.append('<ellipse cx="0" cy="2" rx="120" ry="16" fill="#000" opacity=".18"/>')
    # legs + feet
    for sx, lift in ((-1, lift_l), (1, lift_r)):
        g.append(f'<g {sw}><rect x="{sx*24-19}" y="{-135-lift}" width="38" height="{112}" rx="14" fill="#f6f6f2"/>'
                 f'<ellipse cx="{sx*26}" cy="{-18-lift}" rx="32" ry="15" fill="{SKIN}"/></g>')
    # torso
    g.append(f'<g {sw}><path d="M-62,-300 Q0,-322 62,-300 L78,-146 Q0,-128 -78,-146 Z" fill="{KURTA}"/>'
             f'<path d="M-18,-306 Q0,-290 18,-306" fill="none" stroke="{GOLD}" stroke-width="5"/>'
             f'<circle cx="0" cy="-288" r="6" fill="{GOLD}"/></g>')
    # arms
    def arm(sx, hx, hy):
        sh = (sx * 60, -284)
        mx, my = sh[0] + (hx - sh[0]) * 0.42, sh[1] + (hy - sh[1]) * 0.42
        return (f'<g {sw}><line x1="{sh[0]}" y1="{sh[1]}" x2="{hx}" y2="{hy}" stroke="{INK}" stroke-width="30"/>'
                f'<line x1="{sh[0]}" y1="{sh[1]}" x2="{hx}" y2="{hy}" stroke="{SKIN}" stroke-width="22"/>'
                f'<line x1="{sh[0]}" y1="{sh[1]}" x2="{mx}" y2="{my}" stroke="{INK}" stroke-width="34"/>'
                f'<line x1="{sh[0]}" y1="{sh[1]}" x2="{mx}" y2="{my}" stroke="{KURTA}" stroke-width="26"/>'
                f'<circle cx="{hx}" cy="{hy}" r="17" fill="{SKIN}"/><circle cx="{hx - sx*8}" cy="{hy - 12}" r="6" fill="{GOLD}" stroke="none"/></g>')
    swing = math.sin(phase) * 22 if walk else 0
    g.append(arm(-1, -92 - swing * 0.3, -170 + swing))
    if point:
        g.append(arm(1, 175, -335 + math.sin(phase * 0.8) * 8))
    else:
        g.append(arm(1, 92 + swing * 0.3, -170 - swing))
    # head
    g.append(f'<g transform="translate(0 {-372 + bob})">')
    g.append(f'<g {sw}><ellipse cx="-76" cy="6" rx="14" ry="20" fill="{SKIN}"/><ellipse cx="76" cy="6" rx="14" ry="20" fill="{SKIN}"/>'
             f'<ellipse cx="0" cy="0" rx="78" ry="72" fill="{SKIN}"/></g>')
    g.append(f'<path d="M-80,-8 L-86,-50 L-62,-36 L-54,-82 L-32,-54 L-14,-96 L4,-60 L26,-92 L38,-56 L64,-78 L64,-38 L86,-50 L80,-8 Q0,-56 -80,-8 Z" fill="#17120f" {sw}/>')
    g.append('<circle cx="-48" cy="30" r="13" fill="#f08a7a" opacity=".55"/><circle cx="48" cy="30" r="13" fill="#f08a7a" opacity=".55"/>')
    ry = 3 if blink else 22
    for sx in (-1, 1):
        ex = sx * 30
        g.append(f'<ellipse cx="{ex}" cy="-4" rx="18" ry="{ry}" fill="#fff" {sw}/>')
        if not blink:
            g.append(f'<circle cx="{ex + look[0]*6}" cy="{-4 + look[1]*5}" r="9" fill="#1b0f08"/><circle cx="{ex + look[0]*6 + 3}" cy="{-8 + look[1]*5}" r="3" fill="#fff"/>')
        g.append(f'<path d="M{ex - 20},-34 Q{ex},-{44 + (6 if shape >= 2 else 0)} {ex + 20},-34" fill="none" stroke="#17120f" stroke-width="6" stroke-linecap="round"/>')
    g.append(f'<path d="M-5,16 Q0,24 7,18" fill="none" stroke="{SKIN_D}" stroke-width="4" stroke-linecap="round"/>')
    g.append(f'<g transform="translate(0 44)">{mouth(shape)}</g>')
    g.append('</g></g>')
    return "".join(g)


def scene_svg(cam, pan, t, items):
    """cam=(scale,cx,cy). items = list of svg strings drawn in world space."""
    s, cx, cy = cam
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            f'<g transform="translate({W/2} {H/2}) scale({s}) translate({-cx} {-cy})">{background(pan, t)}{"".join(items)}</g></svg>')
