"""Engine v2: layered painterly-flat jungle + one parametric rig for the whole original cast."""
import math
import random

W, H = 1280, 720
INK = "#2b1a10"
_uid = [0]


def uid():
    _uid[0] += 1
    return f"u{_uid[0]}"


# ============================================================== BACKGROUNDS (3840 wide layers)
MOODS = {
    "day": dict(sky=("#4fd3f2", "#d4f7ff"), haze="#8fd8d0", far=("#2e9a8a", "#3aab8f"), trunk=("#5a3a2c", "#7a5238", "#3b241a"),
                leaf=("#2f9d4a", "#43b858", "#238a3f", "#6fd06a"), grass=("#5ccf54", "#2f9a3e"), path=("#e9c46f", "#c58f3e"), shaft=0.16, dark=0.0),
    "deep": dict(sky=("#0f4a58", "#2b8a8c"), haze="#1f6f78", far=("#12525e", "#1a6b70"), trunk=("#3a3d3e", "#55595a", "#222627"),
                 leaf=("#1f7d52", "#2a9a62", "#176b46", "#46b878"), grass=("#2e9d5a", "#176f45"), path=("#b9a064", "#8a7040"), shaft=0.13, dark=0.12),
    "camp": dict(sky=("#08202c", "#173f4a"), haze="#0f3340", far=("#0c2c38", "#12414c"), trunk=("#2b2a2e", "#413f45", "#17161a"),
                 leaf=("#17614a", "#1f7a5a", "#104c3a", "#2f9570"), grass=("#1f7a4a", "#0e4d33"), path=("#8f7b50", "#5f4d2f"), shaft=0.05, dark=0.25),
}
LW = 3840


def _grad(i, a, b, vertical=True):
    d = 'x1="0" y1="0" x2="0" y2="1"' if vertical else 'x1="0" y1="0" x2="1" y2="0"'
    return f'<linearGradient id="{i}" {d}><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'


def far_layer(mood, seed=1):
    m = MOODS[mood]; r = random.Random(seed)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{LW}" height="{H}" viewBox="0 0 {LW} {H}"><defs>{_grad("sky", *m["sky"])}{_grad("gf", m["far"][0], m["far"][1])}</defs>',
         f'<rect width="{LW}" height="{H}" fill="url(#sky)"/>']
    if mood == "day":
        for _ in range(7):
            x, y = r.uniform(0, LW), r.uniform(40, 220); k = r.uniform(.8, 1.5)
            s.append(f'<g fill="#fff" opacity=".8"><ellipse cx="{x}" cy="{y}" rx="{90*k}" ry="{24*k}"/><ellipse cx="{x+50*k}" cy="{y-16*k}" rx="{55*k}" ry="{24*k}"/></g>')
        s.append(f'<path d="M0,450 ' + " ".join(f'L{x},{r.uniform(260,400)} L{x+170},450' for x in range(0, LW, 340)) + f' L{LW},450 Z" fill="#79c3d0" opacity=".85"/>')
    # distant slender trees, fogged
    for i in range(46):
        x = i * LW / 46 + r.uniform(-30, 30); w = r.uniform(18, 34); top = r.uniform(-20, 200)
        s.append(f'<rect x="{x}" y="{top}" width="{w}" height="{520-top}" fill="{m["far"][0]}" opacity=".75"/>')
        for k in range(3):
            s.append(f'<ellipse cx="{x+w/2+r.uniform(-40,40)}" cy="{top+k*38+r.uniform(0,25)}" rx="{r.uniform(55,95)}" ry="{r.uniform(26,42)}" fill="{r.choice(m["leaf"])}" opacity=".55"/>')
    s.append(f'<rect y="450" width="{LW}" height="270" fill="url(#gf)"/>')
    s.append(f'<rect width="{LW}" height="{H}" fill="{m["haze"]}" opacity=".18"/>')
    for i in range(10):  # light shafts
        x = r.uniform(0, LW)
        s.append(f'<polygon points="{x},0 {x+60},0 {x-130},620 {x-250},620" fill="#fff" opacity="{m["shaft"]*r.uniform(.5,1)}"/>')
    s.append("</svg>")
    return "".join(s)


def near_layer(mood, seed=2):
    m = MOODS[mood]; r = random.Random(seed)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{LW}" height="{H}" viewBox="0 0 {LW} {H}"><defs>'
         f'{_grad("gn", *m["grass"])}{_grad("pt", *m["path"])}{_grad("tk", m["trunk"][1], m["trunk"][0], False)}</defs>']
    # ground
    s.append(f'<path d="M0,560 Q500,540 1000,556 T2000,552 T3000,560 T{LW},550 L{LW},{H} L0,{H} Z" fill="url(#gn)"/>')
    # path
    s.append(f'<path d="M0,640 Q600,590 1300,625 T2600,610 T{LW},630 L{LW},{H} L0,{H} Z" fill="url(#pt)" stroke="{m["path"][1]}" stroke-width="3" opacity=".95"/>')
    for _ in range(40):
        s.append(f'<ellipse cx="{r.uniform(0,LW)}" cy="{r.uniform(655,715)}" rx="{r.uniform(8,22)}" ry="{r.uniform(4,9)}" fill="{m["path"][1]}" opacity=".55"/>')
    # big trunks with bark
    xs = [140, 520, 980, 1400, 1850, 2300, 2700, 3150, 3560]
    for x in xs:
        x += r.uniform(-60, 60); w = r.uniform(80, 150)
        s.append(f'<path d="M{x-w/2},600 Q{x-w*0.42},300 {x-w*0.34},-20 L{x+w*0.34},-20 Q{x+w*0.45},300 {x+w/2},600 Z" fill="url(#tk)" stroke="#120b08" stroke-width="3"/>')
        for k in range(9):
            bx = x - w * 0.4 + k * w * 0.1 + r.uniform(-4, 4)
            s.append(f'<path d="M{bx},{r.uniform(-10,60)} Q{bx+r.uniform(-9,9)},300 {bx+r.uniform(-6,6)},{r.uniform(540,600)}" fill="none" stroke="{m["trunk"][2]}" stroke-width="{r.uniform(2,5)}" opacity=".6"/>')
        s.append(f'<path d="M{x-w*0.15},40 Q{x-w*0.12},300 {x-w*0.2},590" fill="none" stroke="#fff" stroke-width="5" opacity=".08"/>')
        for k in range(3):
            s.append(f'<ellipse cx="{x+r.uniform(-w*0.3,w*0.3)}" cy="{r.uniform(380,590)}" rx="{r.uniform(14,34)}" ry="{r.uniform(8,16)}" fill="#3f9a4a" opacity=".55"/>')
        s.append(f'<ellipse cx="{x}" cy="602" rx="{w*0.75}" ry="14" fill="#000" opacity=".22"/>')
    # canopy along the top
    for i in range(60):
        x = r.uniform(-50, LW + 50); y = r.uniform(-30, 90); c = r.choice(m["leaf"])
        s.append(f'<ellipse cx="{x}" cy="{y}" rx="{r.uniform(70,130)}" ry="{r.uniform(36,70)}" fill="{c}" stroke="#0f3a22" stroke-width="2" opacity=".96"/>')
        s.append(f'<ellipse cx="{x+14}" cy="{y-12}" rx="{r.uniform(35,70)}" ry="{r.uniform(14,30)}" fill="{m["leaf"][3]}" opacity=".55"/>')
    # bushes + flowers
    cols = ["#e53935", "#ffcc00", "#9c27b0", "#ff8f00", "#ff4081", "#42a5f5"]
    for i in range(34):
        x = r.uniform(0, LW); y = r.uniform(560, 600); k = r.uniform(.8, 1.7)
        s.append(f'<g transform="translate({x} {y})"><ellipse cx="0" cy="0" rx="{70*k}" ry="{38*k}" fill="{r.choice(m["leaf"][:3])}" stroke="#0f3a22" stroke-width="2"/>'
                 f'<ellipse cx="{-14*k}" cy="{-12*k}" rx="{34*k}" ry="{15*k}" fill="{m["leaf"][3]}" opacity=".5"/></g>')
        if r.random() < .55:
            for j in range(4):
                fx, fy = x + r.uniform(-50, 50) * k, y + r.uniform(-38, 8) * k
                s.append(f'<line x1="{fx}" y1="{fy+14}" x2="{fx}" y2="{fy}" stroke="#1a6b2d" stroke-width="3"/><circle cx="{fx}" cy="{fy}" r="{r.uniform(7,12)}" fill="{r.choice(cols)}" stroke="#4a1a0a" stroke-width="1.5"/>')
    for i in range(160):  # grass tufts
        x = r.uniform(0, LW); y = r.uniform(575, 715)
        s.append(f'<path d="M{x},{y} L{x-5},{y-20} L{x+2},{y-8} L{x+7},{y-24} L{x+9},{y} Z" fill="{m["leaf"][r.randint(0,2)]}" opacity=".85"/>')
    if m["dark"]:
        s.append(f'<rect width="{LW}" height="{H}" fill="#000814" opacity="{m["dark"]}"/>')
    s.append("</svg>")
    return "".join(s)


# ============================================================== CAST (original characters)
CAST = {
    # hero
    "chotu":  dict(skin="#d99a5e", hair="#17120f", style="spiky", top="#2b6fd6", bottom="#f4f1e8", body="slim", sc=1.0, extra=["bands"], bandc="#e53935"),
    "gudiya": dict(skin="#e0a56c", hair="#4a2418", style="ponytails", top="#f6c32f", bottom="#f6c32f", body="girl", sc=0.93, extra=["bindi"], dress=True),
    "bablu":  dict(skin="#e3a972", hair="#17120f", style="tuft", top="#e53935", bottom="#e53935", body="kid", sc=0.62, extra=[], shorts=True),
    "moti":   dict(skin="#c98a4f", hair="#2a1a12", style="messy", top="#e8782a", bottom="#3d3a8a", body="fat", sc=1.05, extra=["earring", "cap_none"]),
    "tinku":  dict(skin="#d8935a", hair="#17120f", style="cap", cap="#c62828", top="#8a5a3a", bottom="#3a3a46", body="kid2", sc=0.8, extra=[]),
    "pinku":  dict(skin="#d8935a", hair="#17120f", style="cap", cap="#c62828", top="#5a8a5a", bottom="#3a3a46", body="kid2", sc=0.8, extra=[]),
    "mithu":  dict(kind="monkey", fur="#8a5a2e", face="#e8c9a0", top="#27ae9a", sc=0.7),
    "jugnu":  dict(kind="fairy", skin="#f0c08a", hair="#f6e27a", top="#ffd54a", sc=0.45),
    "sardar": dict(skin="#b87843", hair="#101010", style="turban", cap="#f57c00", top="#3b2f2f", bottom="#5b4a3a", body="big", sc=1.15, extra=["beard", "moustache", "axe", "earring"]),
    "daku1":  dict(skin="#c58650", hair="#101010", style="turban", cap="#7e57c2", top="#6b6b6b", bottom="#4a3a2a", body="slim", sc=1.0, extra=["moustache"]),
    "daku2":  dict(skin="#a8703d", hair="#101010", style="bald", top="#8a3b2b", bottom="#3a3a3a", body="fat", sc=1.0, extra=["moustache", "stick"]),
}
SKINSH = {"#d99a5e": "#b87a42"}


def _shade(c, k=0.82):
    c = c.lstrip("#"); r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


MOUTH_OPEN = {0: None, 1: (11, 6), 2: (11, 14), 3: (22, 20)}


def _mouth(shape, emo):
    if shape == 0:
        if emo == "happy":
            return f'<path d="M-20,-2 Q0,16 20,-2" fill="#fff" stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>'
        if emo == "sad" or emo == "scared":
            return f'<path d="M-14,6 Q0,-4 14,6" fill="none" stroke="{INK}" stroke-width="3.5" stroke-linecap="round"/>'
        if emo == "angry":
            return f'<path d="M-16,4 Q0,-2 16,4" fill="none" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>'
        return f'<path d="M-15,0 Q0,8 15,0" fill="none" stroke="{INK}" stroke-width="3.5" stroke-linecap="round"/>'
    if shape == 1:
        return f'<ellipse cx="0" cy="3" rx="11" ry="6" fill="#6b1c1c" stroke="{INK}" stroke-width="2.5"/>'
    if shape == 2:
        return f'<ellipse cx="0" cy="6" rx="11" ry="14" fill="#6b1c1c" stroke="{INK}" stroke-width="2.5"/><ellipse cx="0" cy="13" rx="7" ry="5" fill="#e0606a"/>'
    return (f'<path d="M-23,-3 Q0,-8 23,-3 Q21,26 0,28 Q-21,26 -23,-3 Z" fill="#6b1c1c" stroke="{INK}" stroke-width="2.5" stroke-linejoin="round"/>'
            f'<path d="M-20,-1 Q0,-5 20,-1 L18,8 Q0,5 -18,8 Z" fill="#fff"/><ellipse cx="0" cy="20" rx="11" ry="6" fill="#e0606a"/>')


BROW = {"neutral": (0, 0), "happy": (-3, 4), "angry": (10, -4), "sad": (-9, 6), "scared": (-6, -6)}


def _eyes(c, blink, look, emo, size=1.0):
    g = []
    ry = 3 if blink else 21 * size
    bl, bo = BROW.get(emo, (0, 0))
    for sx in (-1, 1):
        ex = sx * 29
        g.append(f'<ellipse cx="{ex}" cy="-3" rx="{17*size}" ry="{ry}" fill="#fff" stroke="{INK}" stroke-width="2.5"/>')
        if not blink:
            px, py = ex + look[0] * 6, -3 + look[1] * 6
            g.append(f'<circle cx="{px}" cy="{py}" r="7" fill="#1b0f08"/><circle cx="{px+2.5}" cy="{py-3}" r="2.5" fill="#fff"/>')
        # brow: inner end raised for sad/scared, lowered for angry
        inner_y = -36 + (bl if sx else bl)
        outer_y = -36 - bl * 0.3 + bo * 0.0
        if emo == "angry":
            x1, y1, x2, y2 = ex - sx * 20, -34, ex + sx * 20 * -1, -34
            x_in, x_out = ex - sx * 18, ex + sx * 18
            g.append(f'<path d="M{x_in},{-26} Q{ex},{-40} {x_out},{-46}" fill="none" stroke="#17120f" stroke-width="6" stroke-linecap="round"/>')
        elif emo in ("sad", "scared"):
            x_in, x_out = ex - sx * 18, ex + sx * 18
            g.append(f'<path d="M{x_in},{-50} Q{ex},{-46} {x_out},{-36}" fill="none" stroke="#17120f" stroke-width="5.5" stroke-linecap="round"/>')
        else:
            lift = -4 if emo == "happy" else 0
            g.append(f'<path d="M{ex-19},{-34+lift} Q{ex},{-45+lift} {ex+19},{-34+lift}" fill="none" stroke="#17120f" stroke-width="5.5" stroke-linecap="round"/>')
    return "".join(g)


HAIR = {
    "spiky": "M-80,-8 L-86,-52 L-62,-38 L-54,-84 L-32,-56 L-14,-98 L4,-62 L26,-94 L38,-58 L64,-80 L64,-40 L86,-52 L80,-8 Q0,-58 -80,-8 Z",
    "tuft": "M-60,-30 Q0,-70 60,-30 Q40,-52 8,-56 Q14,-92 -4,-96 Q-12,-70 -30,-52 Q-50,-44 -60,-30 Z",
    "messy": "M-82,-4 Q-92,-60 -40,-72 Q-20,-98 8,-80 Q36,-92 56,-66 Q92,-50 82,-4 Q40,-50 0,-48 Q-40,-50 -82,-4 Z",
    "ponytails": "M-80,0 Q-92,-70 -10,-76 Q70,-82 80,0 Q50,-44 0,-46 Q-50,-44 -80,0 Z",
}


def _hair(p, front=True):
    st = p.get("style")
    if st in HAIR:
        return f'<path d="{HAIR[st]}" fill="{p["hair"]}" stroke="{INK}" stroke-width="2.5" stroke-linejoin="round"/>'
    if st == "cap":
        return (f'<path d="M-82,-6 Q-80,-78 0,-80 Q80,-78 82,-6 Q40,-30 0,-30 Q-40,-30 -82,-6 Z" fill="{p["cap"]}" stroke="{INK}" stroke-width="2.5"/>'
                f'<path d="M-82,-6 Q-100,-4 -112,4 Q-70,-14 -40,-22 Z" fill="{_shade(p["cap"],.8)}" stroke="{INK}" stroke-width="2.5"/>')
    if st == "turban":
        return (f'<path d="M-86,-4 Q-90,-84 0,-96 Q90,-84 86,-4 Q40,-30 0,-34 Q-40,-30 -86,-4 Z" fill="{p["cap"]}" stroke="{INK}" stroke-width="2.5"/>'
                f'<path d="M-70,-30 Q0,-56 70,-30 M-76,-50 Q0,-76 76,-50" fill="none" stroke="{_shade(p["cap"],.7)}" stroke-width="4"/>'
                f'<path d="M60,-60 Q108,-40 100,24" fill="none" stroke="{p["cap"]}" stroke-width="16" stroke-linecap="round"/>')
    return ""


def _limb(sx, sh, hand, sleeve, skin, wsl=26, wsk=20):
    mx, my = sh[0] + (hand[0] - sh[0]) * 0.45, sh[1] + (hand[1] - sh[1]) * 0.45
    out = ""
    if sleeve:
        out += f'<line x1="{sh[0]}" y1="{sh[1]}" x2="{mx}" y2="{my}" stroke="{INK}" stroke-width="{wsl+4}" stroke-linecap="round"/><line x1="{sh[0]}" y1="{sh[1]}" x2="{mx}" y2="{my}" stroke="{sleeve}" stroke-width="{wsl}" stroke-linecap="round"/>'
    out = (f'<line x1="{sh[0]}" y1="{sh[1]}" x2="{hand[0]}" y2="{hand[1]}" stroke="{INK}" stroke-width="{wsk+4}" stroke-linecap="round"/>'
           f'<line x1="{sh[0]}" y1="{sh[1]}" x2="{hand[0]}" y2="{hand[1]}" stroke="{skin}" stroke-width="{wsk}" stroke-linecap="round"/>') + out
    out += f'<circle cx="{hand[0]}" cy="{hand[1]}" r="{wsk*0.85}" fill="{skin}" stroke="{INK}" stroke-width="2.5"/>'
    return out


POSES = {  # hand targets (left, right) relative to feet origin, y up negative
    "idle": ((-88, -165), (88, -165)),
    "walk": None,
    "point": ((-88, -165), (180, -335)),
    "cheer": ((-120, -420), (120, -420)),
    "scared": ((-70, -340), (70, -340)),
    "fist": ((-88, -165), (130, -300)),
    "hips": ((-96, -195), (96, -195)),
    "wave": ((-88, -165), (130, -400)),
    "hold": ((-88, -165), (110, -230)),
}
BODY = {  # shoulder half-width, hem half-width, torso top, hem y, leg gap, belly
    "slim": (56, 66, -300, -150, 24, 0), "girl": (50, 70, -296, -140, 20, 0), "kid": (46, 52, -280, -170, 18, 0),
    "kid2": (50, 58, -290, -160, 20, 0), "fat": (86, 108, -300, -140, 34, 26), "big": (92, 104, -306, -148, 38, 12),
}


def human(name, x, y, flip=1, shape=0, blink=False, bob=0.0, phase=0.0, pose="idle", emo="neutral", look=(0, 0), talk_tilt=0.0, scale=1.0):
    p = CAST[name]
    if p.get("kind") == "monkey":
        return monkey(name, x, y, flip, shape, blink, bob, phase, pose, emo, look, scale)
    if p.get("kind") == "fairy":
        return fairy(name, x, y, flip, shape, blink, bob, phase, scale)
    k = uid(); sc = p["sc"] * scale
    bsh, bhem, ttop, them, gap, belly = BODY[p["body"]]
    head_k = 1.18 if p["body"] in ("kid", "kid2") else 1.0
    skin = p["skin"]; skinD = _shade(skin, .83)
    sp = math.sin(phase) if pose == "walk" else 0.0
    ll, lr = max(0, sp) * 16, max(0, -sp) * 16
    g = [f'<g transform="translate({x} {y}) scale({flip*sc} {sc})">',
         '<ellipse cx="0" cy="3" rx="125" ry="15" fill="#000" opacity=".2"/>']
    shorts = p.get("shorts"); dress = p.get("dress")
    # legs
    for sx, lift in ((-1, ll), (1, lr)):
        if dress:
            g.append(f'<rect x="{sx*gap-11}" y="{-100-lift}" width="22" height="86" rx="9" fill="{skin}" stroke="{INK}" stroke-width="2.5"/>')
        elif shorts:
            g.append(f'<rect x="{sx*gap-12}" y="{-120-lift}" width="24" height="106" rx="9" fill="{skin}" stroke="{INK}" stroke-width="2.5"/>')
        else:
            g.append(f'<rect x="{sx*gap-17}" y="{-140-lift}" width="34" height="122" rx="13" fill="{p["bottom"]}" stroke="{INK}" stroke-width="2.5"/>'
                     f'<rect x="{sx*gap-17}" y="{-140-lift}" width="12" height="122" rx="6" fill="#000" opacity=".08"/>')
        g.append(f'<ellipse cx="{sx*gap+sx*3}" cy="{-14-lift}" rx="26" ry="12" fill="{skin}" stroke="{INK}" stroke-width="2.5"/>')
    # back arm (left)
    hands = POSES[pose] if POSES.get(pose) else None
    swing = math.sin(phase) * 24 if pose == "walk" else 0
    if pose == "walk":
        hl, hr = (-(bsh + 30) - swing * .3, -170 + swing), ((bsh + 30) + swing * .3, -170 - swing)
    else:
        hl, hr = hands
    sleeve = None if p["body"] in ("fat",) and p["top"] == "#e8782a" and False else p["top"]
    if p.get("style") == "turban" and name != "sardar":
        sleeve = p["top"]
    g.append(_limb(-1, (-bsh + 4, ttop + 14), hl, sleeve, skin))
    # torso
    top = p["top"]
    if dress:
        g.append(f'<path d="M-{bsh},{ttop} Q0,{ttop-20} {bsh},{ttop} L{bhem+20},{them+30} Q0,{them+48} -{bhem+20},{them+30} Z" fill="{top}" stroke="{INK}" stroke-width="2.5"/>'
                 f'<path d="M-{bsh*0.6},{ttop+30} Q0,{ttop+52} {bsh*0.6},{ttop+30}" fill="none" stroke="#fff" stroke-width="4" opacity=".6"/>')
    else:
        g.append(f'<path d="M-{bsh},{ttop} Q0,{ttop-22} {bsh},{ttop} L{bhem+belly*0.2},{them} Q{belly*0.2},{them+22+belly} -{bhem+belly*0.2},{them} Z" fill="{top}" stroke="{INK}" stroke-width="2.5"/>'
                 f'<path d="M{bsh*0.25},{ttop+10} Q{bhem*0.9},{(ttop+them)/2} {bhem*0.6},{them-4}" fill="none" stroke="#000" stroke-width="12" opacity=".08"/>')
        if p["body"] == "big" or name in ("daku2",):
            g.append(f'<path d="M-{bsh*0.5},{ttop+6} L0,{ttop+60} L{bsh*0.5},{ttop+6}" fill="none" stroke="{_shade(top,.6)}" stroke-width="5"/>')
        if "bands" in p.get("extra", []):
            g.append(f'<rect x="-{bhem}" y="{them-8}" width="{bhem*2}" height="14" fill="{p["bandc"]}" stroke="{INK}" stroke-width="2"/>')
    # front arm (right) and props
    if "axe" in p.get("extra", []):
        hr = (118, -260)
        g.append(f'<line x1="118" y1="-170" x2="150" y2="-410" stroke="#5a3a1c" stroke-width="12" stroke-linecap="round"/>'
                 f'<path d="M150,-410 Q205,-430 215,-370 Q190,-350 150,-352 Z" fill="#c8cdd2" stroke="{INK}" stroke-width="3"/>')
    if "stick" in p.get("extra", []):
        hr = (118, -230)
        g.append(f'<line x1="100" y1="-110" x2="150" y2="-390" stroke="#6a4420" stroke-width="13" stroke-linecap="round"/>')
    g.append(_limb(1, (bsh - 4, ttop + 14), hr, sleeve, skin))
    if "bands" in p.get("extra", []):
        pass
    # head
    hs = head_k
    g.append(f'<g transform="translate(0 {-372*(0.92 if hs>1 else 1) + bob}) scale({hs}) rotate({talk_tilt})">')
    if p["body"] in ("fat",):
        fw, fh = 84, 74
    elif p["body"] == "big":
        fw, fh = 80, 74
    elif p["body"] == "girl":
        fw, fh = 72, 70
    else:
        fw, fh = 76, 72
    if p.get("style") == "ponytails":
        g.append(f'<path d="M-70,-20 Q-130,10 -112,80 Q-92,40 -66,20 Z" fill="{p["hair"]}" stroke="{INK}" stroke-width="2.5"/><path d="M70,-20 Q130,10 112,80 Q92,40 66,20 Z" fill="{p["hair"]}" stroke="{INK}" stroke-width="2.5"/>')
    g.append(f'<ellipse cx="{-fw}" cy="6" rx="14" ry="20" fill="{skin}" stroke="{INK}" stroke-width="2.5"/><ellipse cx="{fw}" cy="6" rx="14" ry="20" fill="{skin}" stroke="{INK}" stroke-width="2.5"/>')
    if "earring" in p.get("extra", []):
        g.append(f'<circle cx="{-fw-6}" cy="26" r="9" fill="none" stroke="#f2c230" stroke-width="4"/>')
    g.append(f'<clipPath id="{k}"><ellipse cx="0" cy="0" rx="{fw}" ry="{fh}"/></clipPath>'
             f'<ellipse cx="0" cy="0" rx="{fw}" ry="{fh}" fill="{skin}" stroke="{INK}" stroke-width="2.5"/>'
             f'<g clip-path="url(#{k})"><ellipse cx="{fw*0.5}" cy="{fh*0.55}" rx="{fw*1.0}" ry="{fh*0.9}" fill="{skinD}" opacity=".35"/>'
             f'<ellipse cx="-{fw*0.38}" cy="-{fh*0.3}" rx="{fw*0.26}" ry="{fh*0.2}" fill="#fff" opacity=".12"/></g>')
    if p["body"] in ("fat", "big"):
        g.append(f'<ellipse cx="0" cy="{fh*0.62}" rx="{fw*0.7}" ry="{fh*0.35}" fill="{skin}" opacity="0"/>')
    g.append(_hair(p))
    if p.get("style") == "ponytails":
        g.append(f'<path d="M-6,-72 L-30,-12 Q-6,-50 6,-72 Z" fill="{_shade(p["hair"],.8)}" opacity=".5"/>')
    g.append(f'<circle cx="-{fw*0.62}" cy="30" r="13" fill="#f08a7a" opacity=".5"/><circle cx="{fw*0.62}" cy="30" r="13" fill="#f08a7a" opacity=".5"/>')
    g.append(_eyes(p, blink, look, emo, 1.1 if p["body"] in ("kid", "kid2") else 1.0))
    g.append(f'<path d="M-5,16 Q0,25 7,18" fill="none" stroke="{_shade(skin,.65)}" stroke-width="3.5" stroke-linecap="round"/>')
    if "bindi" in p.get("extra", []):
        g.append('<circle cx="0" cy="-30" r="5" fill="#d81b60"/>')
    ex = p.get("extra", [])
    if "moustache" in ex:
        g.append(f'<path d="M-30,32 Q-12,24 0,32 Q12,24 30,32 Q12,42 0,36 Q-12,42 -30,32 Z" fill="#101010" stroke="{INK}" stroke-width="2"/>')
    g.append(f'<g transform="translate(0 {46 if p["body"] not in ("kid","kid2") else 44})">{_mouth(shape, emo)}</g>')
    if "beard" in ex:
        g.append(f'<path d="M-62,34 Q-60,92 0,100 Q60,92 62,34 Q40,70 0,72 Q-40,70 -62,34 Z" fill="#101010" stroke="{INK}" stroke-width="2.5"/>')
        g.append(f'<g transform="translate(0 46)">{_mouth(shape, emo)}</g>')
    g.append('</g></g>')
    return "".join(g)


def monkey(name, x, y, flip, shape, blink, bob, phase, pose, emo, look, scale):
    p = CAST[name]; sc = p["sc"] * scale; fur, face = p["fur"], p["face"]
    sw = math.sin(phase) * 8
    g = [f'<g transform="translate({x} {y}) scale({flip*sc} {sc})">', '<ellipse cx="0" cy="3" rx="95" ry="12" fill="#000" opacity=".2"/>']
    g.append(f'<path d="M-40,-90 Q-150,-120 -120,-260 Q-100,-300 -70,-270" fill="none" stroke="{fur}" stroke-width="22" stroke-linecap="round"/>')
    for sx in (-1, 1):
        g.append(f'<rect x="{sx*26-14}" y="-130" width="28" height="118" rx="12" fill="{fur}" stroke="{INK}" stroke-width="2.5"/><ellipse cx="{sx*28}" cy="-12" rx="28" ry="12" fill="{face}" stroke="{INK}" stroke-width="2.5"/>')
    g.append(f'<path d="M-62,-290 Q0,-312 62,-290 L70,-130 Q0,-112 -70,-130 Z" fill="{fur}" stroke="{INK}" stroke-width="2.5"/><ellipse cx="0" cy="-210" rx="36" ry="62" fill="{face}" opacity=".9"/>')
    hl, hr = (POSES[pose] if POSES.get(pose) else ((-80, -170 + sw), (80, -170 - sw)))
    g.append(_limb(-1, (-58, -280), (hl[0], hl[1]), None, fur, 0, 20)); g.append(_limb(1, (58, -280), (hr[0], hr[1]), None, fur, 0, 20))
    g.append(f'<g transform="translate(0 {-372+bob})">')
    for sx in (-1, 1):
        g.append(f'<circle cx="{sx*78}" cy="-4" r="30" fill="{fur}" stroke="{INK}" stroke-width="2.5"/><circle cx="{sx*78}" cy="-4" r="17" fill="{face}"/>')
    g.append(f'<ellipse cx="0" cy="0" rx="76" ry="70" fill="{fur}" stroke="{INK}" stroke-width="2.5"/>'
             f'<path d="M-52,-22 Q-30,-52 0,-30 Q30,-52 52,-22 Q60,30 24,58 Q0,66 -24,58 Q-60,30 -52,-22 Z" fill="{face}" stroke="{INK}" stroke-width="2"/>')
    g.append(_eyes(p, blink, look, emo, 1.0).replace('cx="-29"', 'cx="-26"').replace('cx="29"', 'cx="26"'))
    g.append(f'<ellipse cx="0" cy="20" rx="7" ry="5" fill="#3a2410"/><g transform="translate(0 42) scale(.9)">{_mouth(shape, emo)}</g>')
    g.append('</g></g>')
    return "".join(g)


def fairy(name, x, y, flip, shape, blink, bob, phase, scale):
    p = CAST[name]; sc = p["sc"] * scale
    fl = math.sin(phase * 3) * 0.35
    g = [f'<g transform="translate({x} {y + math.sin(phase)*10}) scale({flip*sc} {sc})">',
         '<circle cx="0" cy="-260" r="230" fill="#fff3a0" opacity=".16"/><circle cx="0" cy="-260" r="150" fill="#fff3a0" opacity=".2"/>']
    for sx in (-1, 1):
        g.append(f'<g transform="translate({sx*30} -300) scale({sx} 1) rotate({-30+fl*40})"><ellipse cx="90" cy="-40" rx="110" ry="52" fill="#aee9ff" opacity=".7" stroke="#6bc4e8" stroke-width="3"/><ellipse cx="80" cy="30" rx="70" ry="34" fill="#d9f6ff" opacity=".7" stroke="#6bc4e8" stroke-width="3"/></g>')
    g.append(f'<path d="M-34,-300 Q0,-318 34,-300 L40,-170 Q0,-150 -40,-170 Z" fill="{p["top"]}" stroke="{INK}" stroke-width="3"/>')
    for sx in (-1, 1):
        g.append(f'<line x1="{sx*14}" y1="-172" x2="{sx*18}" y2="-90" stroke="{p["skin"]}" stroke-width="16" stroke-linecap="round"/>')
    g.append(f'<g transform="translate(0 {-372+bob})"><path d="M-70,0 Q-80,-84 0,-86 Q80,-84 70,0 Q40,-40 0,-44 Q-40,-40 -70,0 Z" fill="{p["hair"]}" stroke="{INK}" stroke-width="2.5"/>'
             f'<ellipse cx="0" cy="4" rx="64" ry="62" fill="{p["skin"]}" stroke="{INK}" stroke-width="2.5"/>'
             f'<path d="M-70,0 Q-80,-84 0,-86 Q80,-84 70,0 Q40,-40 0,-44 Q-40,-40 -70,0 Z" fill="{p["hair"]}" stroke="{INK}" stroke-width="2.5"/>'
             f'<circle cx="-40" cy="26" r="11" fill="#f08a7a" opacity=".5"/><circle cx="40" cy="26" r="11" fill="#f08a7a" opacity=".5"/>'
             + _eyes(p, blink, (0, 0), "happy", 1.05).replace('cx="-29"', 'cx="-25"').replace('cx="29"', 'cx="25"') +
             f'<g transform="translate(0 40) scale(.85)">{_mouth(shape, "happy")}</g><circle cx="0" cy="-70" r="8" fill="#fff3a0" stroke="#e8b800" stroke-width="2"/></g>')
    g.append('</g>')
    return "".join(g)


def sparkle(x, y, t, n=8):
    s = []
    for i in range(n):
        a = t * 2 + i * 2.4; r = 40 + 30 * math.sin(t * 3 + i)
        s.append(f'<circle cx="{x+math.cos(a)*r*1.6}" cy="{y+math.sin(a)*r}" r="{3+2*math.sin(t*5+i)}" fill="#fff6b0" opacity=".9"/>')
    return "".join(s)
