"""Draws the "How buildctl works" page: five animated walks with narration and a printing receipt.

Hand-made input for milestone 0.5.2. Phase 55 adapts it for the site (see docs/ROADMAP.md).
"""
import html, json, math
E = html.escape
import os
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "ui", "buildctl_ui", "web", "docs", "how-it-works", "index.html")

# ---------- drawing helpers (each svg gets its own marker ids) ----------
class D:
    def __init__(self, key):
        self.k = key
        self.b = []
    def add(self, s): self.b.append(s)
    def g(self, id, inner, cls=""):
        return f'<g class="el {cls}" id="{id}">{inner}</g>' if id else inner
    def text(self, x, y, s, cls="s", anchor="middle"):
        return f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}">{E(s)}</text>'
    def box(self, x, y, w, h, title, subs=(), kind="", id=None, mono=False, tsize=13, lock=False, cls=""):
        o = f'<rect class="bx {kind}" x="{x}" y="{y}" width="{w}" height="{h}" rx="6"/>'
        n = 1 + len(subs); lh = 15
        top = y + h/2 - (n-1)*lh/2 + 4
        tx = x + w/2 + (8 if lock else 0)
        o += f'<text class="t{" mono" if mono else ""}" x="{tx}" y="{top}" text-anchor="middle" font-size="{tsize}">{E(title)}</text>'
        if lock:
            tw = len(title) * tsize * 0.30
            o += self.lock(tx - tw - 14, top - 11)
        for i, s in enumerate(subs):
            o += self.text(x + w/2, top + (i+1)*lh, s)
        return self.g(id, o, cls)
    def lock(self, x, y):
        return (f'<g class="lock" transform="translate({x:.1f} {y:.1f})"><path d="M3 6V4a3 3 0 0 1 6 0v2" fill="none"/>'
                f'<rect x="1" y="6" width="10" height="7" rx="1.5"/></g>')
    def zone(self, x, y, w, h, label, kind="", id=None, extra=""):
        return self.g(id, f'<rect class="zone {kind}" x="{x}" y="{y}" width="{w}" height="{h}" rx="9"/>'
                          f'<text class="zl {kind}" x="{x+14}" y="{y+22}">{E(label)}</text>{extra}')
    def fence(self, x, y, w, h, label, sub=None, id=None):
        o = f'<rect class="rail" x="{x}" y="{y}" width="{w}" height="{h}" rx="4"/>'
        o += f'<rect class="rail" x="{x+5}" y="{y+5}" width="{w-10}" height="{h-10}" rx="2"/>'
        for px in range(x + 16, x + w - 8, 26):
            o += f'<rect class="post" x="{px-2}" y="{y-4}" width="4" height="13" rx="1"/>'
            o += f'<rect class="post" x="{px-2}" y="{y+h-9}" width="4" height="13" rx="1"/>'
        for py in range(y + 22, y + h - 8, 26):
            o += f'<rect class="post" x="{x-4}" y="{py-2}" width="13" height="4" rx="1"/>'
            o += f'<rect class="post" x="{x+w-9}" y="{py-2}" width="13" height="4" rx="1"/>'
        o += f'<text class="zl fence" x="{x+18}" y="{y+28}">{E(label)}</text>'
        if sub:
            o += self.text(x + 18, y + 44, sub, "s", "start")
        return self.g(id, o)
    def receipt(self, x, y, id=None, w=86, h=44):
        pts = [f"{x},{y}", f"{x+w},{y}"] + [f"{x + w - i*(w/8):.1f},{y + h + (0 if i % 2 == 0 else 5)}" for i in range(9)]
        o = f'<polygon class="slip" points="{" ".join(pts)}"/>'
        o += f'<text class="slipT" x="{x+w/2}" y="{y+17}" text-anchor="middle">Receipt</text>'
        o += f'<text class="slipS" x="{x+w/2}" y="{y+32}" text-anchor="middle">tested, reviewed</text>'
        return self.g(id, o, "hide")
    def arrow(self, d, kind="", label=None, lx=0, ly=0, anchor="middle", id=None, dash=False):
        m = f"{self.k}-m{kind or 'n'}"
        pid = f' id="{id}-p"' if id else ""
        s = f'<path{pid} class="ar {kind}{" dash" if dash else ""}" d="{d}" marker-end="url(#{m})"/>'
        if label:
            for i, line in enumerate(label.split("|")):
                s += f'<text class="al {kind}" x="{lx}" y="{ly+i*13}" text-anchor="{anchor}">{E(line)}</text>'
        return self.g(id, s)
    def mover(self, id, d):
        return f'<path id="{id}-p" d="{d}" fill="none" stroke="none"/>'
    def svg(self, w, h, label, minw=680):
        cols = {"n": "#8796b5", "amber": "#f5a524", "green": "#2fd58a", "cyan": "#22b8f0", "purple": "#a98bff", "red": "#ff6b6f"}
        defs = "<defs>" + "".join(
            f'<marker id="{self.k}-m{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>'
            for k, c in cols.items()) + "</defs>"
        return (f'<svg id="svg{self.k}" viewBox="0 0 {w} {h}" style="--minw:{minw}px" role="img" aria-label="{E(label)}">{defs}'
                + "".join(self.b) + '<circle class="dot" r="6" cx="-50" cy="-50"/></svg>')

def steps(lst):
    out = []
    for s in lst:
        lit, move, tone, title, cap = s[:5]
        d = {"lit": lit, "move": move, "tone": tone, "title": title, "cap": cap}
        if len(s) > 5: d["tag"] = s[5]
        out.append(d)
    return out

# ---------- 1. The loop ----------
def loop():
    d = D("C")
    cx, cy, r = 440, 300, 180
    P = lambda a, rr=r: (cx + rr*math.cos(math.radians(a)), cy + rr*math.sin(math.radians(a)))
    ang = lambda i: -90 + i*360/7
    d.add(f'<circle class="ring" cx="{cx}" cy="{cy}" r="{r}"/>')
    # fence arc around build, test, review
    a0, a1 = -56, 80
    rails = ""
    for rr in (232, 240):
        x1, y1 = P(a0, rr); x2, y2 = P(a1, rr)
        rails += f'<path class="railc" d="M{x1:.1f} {y1:.1f} A{rr} {rr} 0 0 1 {x2:.1f} {y2:.1f}"/>'
    for a in range(a0 + 4, a1, 9):
        x1, y1 = P(a, 227); x2, y2 = P(a, 245)
        rails += f'<line class="postl" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
    lx, ly = P(14, 256)
    rails += f'<text class="zl fence" x="{lx:.0f}" y="{ly-4:.0f}">Fenced</text><text class="zl fence" x="{lx:.0f}" y="{ly+12:.0f}">workspace</text>'
    rails += d.text(round(lx), round(ly+30), "no uploads,", "s", "start") + d.text(round(lx), round(ly+44), "tests offline", "s", "start")
    d.add(d.g("C-fence", rails))
    for i in range(7):
        a = ang(i) + 360/14; x, y = P(a)
        d.add(f'<polygon class="chev" points="-5,-5 6,0 -5,5" transform="translate({x:.1f} {y:.1f}) rotate({a+90:.1f})"/>')
    names = [("1 Copy", "fresh, no uploads"), ("2 Build", "Codex writes"), ("3 Test", "your tests"), ("4 Review", "Claude Code reads"),
             ("5 Decide", "sort the problems"), ("6 Save", "reviewed work only"), ("7 Hand over", "branch or PR")]
    for i, (t, s) in enumerate(names):
        x, y = P(ang(i))
        d.add(d.box(x-60, y-22, 120, 44, t, (s,), id=f"C-n{i}"))
    d.add(d.text(cx, cy - 4, "buildctl", "big"))
    d.add(d.text(cx, cy + 20, "keeps the log, the saved work", "s"))
    d.add(d.text(cx, cy + 35, "and the spending cap", "s"))
    d.add(d.box(cx-84, 22, 168, 40, "You lock the plan", kind="amber", id="C-lock", lock=True))
    d.add(f'<path class="gp" d="M{cx} 62 L{cx} 96"/>')
    d.add(d.box(40, 196, 156, 52, "Project history", ("problems and fixes",), id="C-hist"))
    d.add(d.box(40, 290, 156, 52, "Lesson draft", ("Claude Code writes it",), id="C-draft"))
    d.add(d.box(40, 384, 156, 40, "You approve it", kind="amber", id="C-appr"))
    d.add('<path class="gp" d="M118 248 L118 288 M118 342 L118 382"/>')
    ix, iy = P(ang(6)); d.add(f'<path class="gp" d="M{ix-60:.0f} {iy:.0f} L196 222"/>')
    dx, dy = P(ang(4))
    d.add(d.box(150, 506, 172, 40, "You decide if it stops", kind="amber", id="C-rule"))
    d.add(d.arrow(f"M{dx-40:.0f} {dy+22:.0f} L{290} 504", "amber", id="C-arule"))
    bx, by = P(ang(1))
    lesson = f"M118 424 L118 590 L{cx+340} 590 L{cx+340} {by:.0f} L{bx+62:.0f} {by:.0f}"
    d.add(d.arrow(lesson, "amber", "approved lessons reach Codex and Claude Code in later phases", cx+40, 582, id="C-alesson", dash=True))
    chip = f'<rect class="chipr" x="{bx+66:.0f}" y="{by-52:.0f}" width="78" height="24" rx="5"/><text class="chipt" x="{bx+105:.0f}" y="{by-36:.0f}" text-anchor="middle">Lesson 1</text>'
    d.add(d.g("C-chip", chip, "hide"))
    sx, sy = P(ang(5))
    d.add(d.receipt(sx - 43, sy + 30, id="C-receipt"))
    # movers
    for i in range(6):
        x1, y1 = P(ang(i)); x2, y2 = P(ang(i+1))
        d.add(d.mover(f"C-m{i}{i+1}", f"M{x1:.1f} {y1:.1f} A{r} {r} 0 0 1 {x2:.1f} {y2:.1f}"))
    c0x, c0y = P(ang(0))
    d.add(d.mover("C-mlock", f"M{cx} 62 L{c0x:.0f} {c0y-22:.0f}"))
    d.add(d.mover("C-mfix", f"M{dx:.0f} {dy:.0f} Q{cx} {cy} {bx:.0f} {by:.0f}"))
    d.add(d.mover("C-mhist", f"M{ix:.0f} {iy:.0f} L118 222"))
    d.add(d.mover("C-mdraft", "M118 222 L118 316"))
    d.add(d.mover("C-mappr", "M118 316 L118 404"))
    d.add(d.mover("C-mback", f"M{bx+62:.0f} {by:.0f} Q{bx+80:.0f} 40 {cx+84} 42 L{cx} 62 L{c0x:.0f} {c0y-22:.0f}"))
    st = steps([
        (["C-lock", "C-n0"], None, "amber", "You lock the plan", "buildctl works only from the plan you locked: the roadmap, the instructions and any approved lessons. If a file changes, nothing runs until you lock it again.", "This phase"),
        (["C-lock", "C-n0"], "C-mlock", "cyan", "1 Copy", "buildctl makes a fresh copy of your code for this phase. The copy can't upload anything, and your personal AI settings are left out.", "This phase"),
        (["C-n1", "C-fence"], "C-m01", "cyan", "2 Build", "Codex writes the code inside the fenced workspace. It can't touch the log, the saved history or the spending cap.", "This phase"),
        (["C-n2", "C-fence"], "C-m12", "cyan", "3 Test", "Your own tests run with the network off. Codex didn't write them, so it can't grade its own work.", "This phase"),
        (["C-n3", "C-fence"], "C-m23", "cyan", "4 Review", "Claude Code reads every change with tools that can look but can't edit, and lists each problem it finds.", "This phase"),
        (["C-n4"], "C-m34", "red", "5 Decide", "Claude Code found a serious problem that can be fixed. The work goes back to Codex for another try, and that retry costs money.", "This phase"),
        (["C-n1", "C-fence"], "C-mfix", "cyan", "2 Build, again", "Codex fixes what Claude Code found.", "This phase"),
        (["C-n2", "C-fence"], "C-m12", "cyan", "3 Test, again", "The tests run again on the fixed code.", "This phase"),
        (["C-n3", "C-fence"], "C-m23", "cyan", "4 Review, again", "Claude Code checks the fix.", "This phase"),
        (["C-n4", "C-rule", "C-arule"], "C-m34", "green", "5 Decide", "No serious problems are left, so the phase moves on. A problem that blocks the build, or a disagreement the AIs can't settle, would stop here and wait for you.", "This phase"),
        (["C-n5", "C-receipt"], "C-m45", "green", "6 Save", "buildctl checks the files match what Claude Code reviewed, then saves them to your repository with a receipt.", "This phase"),
        (["C-n6"], "C-m56", "cyan", "7 Hand over", "The saved work joins your build, or goes to GitHub as a pull request if you turned that on.", "This phase"),
        (["C-hist"], "C-mhist", "cyan", "Project history", "buildctl writes down the problems Claude Code found and the fixes they needed.", "After the phase"),
        (["C-draft"], "C-mdraft", "cyan", "Lesson draft", "The same problem also cost a paid fix in an earlier phase. When a problem repeats like that, buildctl asks Claude Code to draft a lesson. That call gets no tools at all.", "After the phase"),
        (["C-appr"], "C-mappr", "amber", "You approve it", "You can approve the draft, edit it or turn it down. No agent sees it until you approve it and lock the plan again.", "After the phase"),
        (["C-appr", "C-alesson", "C-chip", "C-n1"], "C-alesson", "amber", "Lesson 1 joins the plan", "From now on, Codex and Claude Code get Lesson 1 whenever a phase touches the files it covers.", "After the phase"),
        (["C-lock", "C-n0", "C-chip"], "C-mback", "cyan", "1 Copy", "The next phase starts from a fresh copy, with Lesson 1 in the locked plan.", "Next phase"),
        (["C-n1", "C-chip", "C-fence"], "C-m01", "cyan", "2 Build", "Codex builds the next phase with Lesson 1 in its instructions.", "Next phase"),
        (["C-n2", "C-chip", "C-fence"], "C-m12", "cyan", "3 Test", "Your tests run with the network off, as before.", "Next phase"),
        (["C-n3", "C-chip", "C-fence"], "C-m23", "cyan", "4 Review", "Claude Code reviews the work and checks it against Lesson 1 as well.", "Next phase"),
        (["C-n4", "C-chip"], "C-m34", "green", "5 Decide", "In this example there are no serious problems, so there's no fix round.", "Next phase"),
        (["C-n5", "C-receipt", "C-chip"], "C-m45", "green", "6 Save", "Saved with a receipt, like every phase.", "Next phase"),
        (["C-n6", "C-chip"], "C-m56", "cyan", "7 Hand over", "The build moves on. Every step of both phases is in the log, where the AIs can't change it.", "Next phase"),
    ])
    return d.svg(880, 620, "buildctl's seven-step loop over two phases: a fix round, a lesson you approve, and the lesson used in the next phase.", 560), st

# ---------- 2. Who can touch what ----------
def zones():
    d = D("A")
    d.add('<text class="zl amber" x="22" y="56">You decide</text>')
    d.add(d.box(250, 30, 400, 44, "Approve pause points and settle disagreements", kind="amber", id="A-s1"))
    d.add(d.box(840, 30, 124, 44, "Write the plan", kind="amber", id="A-s2"))
    d.add(d.box(974, 30, 124, 44, "Approve lessons", kind="amber", id="A-s3"))
    tools = d.zone(20, 130, 186, 370, "Other buildctl tools")
    for i, (t, a, b) in enumerate([("Console", "shows the build; acts only", "through buildctl's commands"),
                                   ("Discover", "helps you write the plan;", "never locks it"),
                                   ("Drafts", "writes release notes;", "never posts them")]):
        y = 186 + i*100
        tools += d.text(36, y, t, "t", "start") + d.text(36, y + 18, a, "s", "start") + d.text(36, y + 33, b, "s", "start")
    d.add(d.g("A-tools", tools))
    d.add(d.zone(250, 130, 400, 370, "buildctl, on your machine", id="A-sup"))
    d.add(d.box(266, 170, 116, 58, "Spending cap", ("checked before", "every paid call"), id="A-cap"))
    d.add(d.box(394, 170, 116, 58, "Phase runner", ("runs the steps,", "sorts problems"), id="A-runner"))
    d.add(d.box(522, 170, 112, 58, "Locked copy", ("of the plan", "and lessons"), id="A-locked", lock=True))
    d.add(d.fence(266, 264, 368, 220, "Fenced workspace", "A fresh copy of your code. Nothing can upload.", id="A-fence"))
    d.add(d.box(284, 324, 104, 64, "Codex", ("builds", "the code"), id="A-codex"))
    d.add(d.box(398, 324, 112, 64, "Claude Code", ("reviews; can look,", "can't edit"), id="A-claude"))
    d.add(d.box(520, 324, 96, 64, "Optional", ("docs writer,", "specialists"), id="A-extra"))
    d.add(d.box(284, 400, 332, 64, "Your tests", ("run with the network off; each AI", "reaches only its own provider"), id="A-tests"))
    d.add(d.arrow("M578 228 L578 262", "", "instructions + matching lessons", 570, 250, "end", id="A-aprompt"))
    d.add(d.arrow("M452 168 L452 76", "amber", "stops and asks you", 460, 124, "start", id="A-astop"))
    d.add(d.zone(740, 130, 340, 370, "Your repository", id="A-repo"))
    d.add(d.box(756, 170, 308, 92, "The plan", ("what to build in each phase,", "instructions and rules, approved lessons"), id="A-plan", lock=True))
    d.add(d.box(756, 278, 236, 56, "Saved work", ("one version per reviewed phase",), id="A-saved"))
    d.add(d.receipt(990, 272, id="A-receipt", w=84, h=44))
    d.add(d.box(756, 350, 308, 50, "Decision records", ("what the AIs disagreed on, and the call",), id="A-dec"))
    d.add(d.box(756, 414, 308, 70, "Receipts and history", ("proof each phase was tested and reviewed,", "and the problems found"), id="A-hist"))
    d.add(d.arrow("M902 76 L902 168", "amber", id="A-aplan"))
    d.add(d.arrow("M1036 76 L1036 168", "amber", "adds to lessons/", 1030, 124, "end", id="A-alessons"))
    d.add(d.arrow("M754 214 L636 214", "amber", "you lock it", 695, 206, id="A-apin"))
    d.add(d.arrow("M652 296 L754 296", "green", "saves only|reviewed work", 703, 276, id="A-acommit"))
    d.add(d.arrow("M754 322 L636 322", "", "fresh copy|each phase", 695, 340, id="A-aclone"))
    d.add(d.arrow("M1064 450 L1104 450 L1104 52 L1100 52", "amber", "repeats become lesson drafts", 1104, 20, "end", id="A-alearn"))
    st = d.zone(250, 530, 400, 136, "The log, kept outside your repository", "purple")
    for i, t in enumerate(["Where the build is", "Every step, in a tamper-evident log", "Review reports", "What each AI did"]):
        st += d.text(270, 576 + i*20, t, "s2", "start")
    d.add(d.g("A-state", st))
    d.add(d.arrow("M450 500 L450 528", "purple", "every step", 460, 518, "start", id="A-alog"))
    rm = d.zone(740, 530, 340, 136, "Optional")
    rm += d.text(760, 578, "GitHub", "t", "start") + d.text(760, 596, "uploads the saved work and can open a pull request", "s", "start")
    rm += d.text(760, 626, "Shared lessons", "t", "start") + d.text(760, 644, "from another project, at a locked version", "s", "start")
    d.add(d.g("A-remote", rm))
    d.add(d.arrow("M910 484 L910 528", "", "if uploading is on", 918, 510, "start", id="A-apush"))
    st = steps([
        (["A-s2", "A-aplan", "A-plan", "A-repo"], "A-aplan", "amber", "You write the plan", "The plan lives in your repository as ordinary files: what to build in each phase, the instructions for the AIs, and your rules."),
        (["A-plan", "A-apin", "A-locked", "A-sup"], "A-apin", "amber", "You lock it", "One command locks the plan as it is right now. buildctl works from its own locked copy, so later edits change nothing until you lock again."),
        (["A-saved", "A-aclone", "A-fence"], "A-aclone", "cyan", "A fresh copy for each phase", "buildctl copies your latest saved work into the fenced workspace. Nothing inside can upload, and your personal AI settings stay out."),
        (["A-locked", "A-aprompt", "A-codex", "A-fence"], "A-aprompt", "cyan", "Instructions go in", "Codex gets the phase instructions, the checks that define done, and any approved lessons that match the files."),
        (["A-codex", "A-tests", "A-fence"], None, "cyan", "Build, then test offline", "Codex writes the code, then your tests run with the network off. Each AI can reach its own provider and nothing else."),
        (["A-claude", "A-extra", "A-fence"], None, "cyan", "A review that can't edit", "Claude Code reads every changed file with tools that can look but can't change anything. A docs writer and specialist reviewers join if you turn them on."),
        (["A-s1", "A-astop", "A-runner", "A-cap"], "A-astop", "amber", "It stops and asks you", "The build waits for you at the pause points you set, on a problem that blocks it, when the AIs can't agree, or when the day's spending cap is reached."),
        (["A-acommit", "A-saved", "A-receipt", "A-dec"], "A-acommit", "green", "Only reviewed work is saved", "buildctl copies only the files this phase may change, and checks they match what Claude Code reviewed. Each phase gets one saved version and a receipt."),
        (["A-alog", "A-state"], "A-alog", "purple", "The log stays outside", "Where the build is, every step it took, the review reports and what each AI did are kept outside your repository, where the AIs can't reach them."),
        (["A-apush", "A-remote", "A-hist"], "A-apush", "cyan", "Uploading is your choice", "If you turn it on, buildctl uploads the saved work and receipts to GitHub and can open a pull request."),
        (["A-hist", "A-alearn", "A-s3"], "A-alearn", "amber", "Repeats become lesson drafts", "When the same problem costs a paid fix in two phases, buildctl asks Claude Code to draft a lesson, then waits for you."),
        (["A-s3", "A-alessons", "A-plan"], "A-alessons", "amber", "You approve the lesson", "Approved lessons go into the plan. The AIs see them only after you lock the plan again."),
        (["A-tools", "A-sup"], None, "cyan", "The other tools stay outside", "The console changes things only by running buildctl's own commands. The plan and release-notes helpers can draft, but they never lock a plan or post anything."),
        (None, None, "cyan", "Who can touch what", "Codex and Claude Code work only inside the fence, and you make the calls marked in amber. buildctl is the only thing that writes to your repository or the log."),
    ])
    return d.svg(1120, 680, "Who can touch what in buildctl: the AIs work inside a fenced workspace, you decide at the top, and only reviewed work is saved to your repository.", 700), st

# ---------- 3. One phase, step by step ----------
def overtime():
    d = D("B")
    lanes = [("You", 50, 86, "amber"), ("buildctl", 136, 80, ""), ("Fenced workspace", 216, 84, "fence"),
             ("Your repository", 300, 80, ""), ("The log", 380, 56, "purple")]
    for name, y, h, k in lanes:
        d.add(f'<rect class="lane {k}" x="20" y="{y}" width="1080" height="{h}"/>')
        d.add(f'<text class="zl {k}" x="32" y="{y + h/2 + 5}">{name}</text>')
    d.add('<line class="railh" x1="20" y1="219" x2="1100" y2="219"/><line class="railh" x1="20" y1="297" x2="1100" y2="297"/>')
    cols = ["Plan", "Lock", "1 Copy", "2 Build", "3 Test", "4 Review", "5 Decide", "6 Save", "7 Hand over", "Learn"]
    X = [196 + i*96 for i in range(10)]
    for i, (x, c) in enumerate(zip(X, cols)):
        d.add(f'<text class="hd el" id="B-h{i}" x="{x}" y="34" text-anchor="middle">{E(c)}</text>')
    def n(i, y, t, s, k="", id=None, lock=False):
        return d.box(X[i]-42, y, 84, 42, t, (s,) if s else (), kind=k, tsize=12, id=id)
    YOU, SUP, SBX, REPO = 62, 155, 236, 319
    d.add(n(0, YOU, "Write plan", "roadmap", "amber", "B-plan"))
    d.add(n(0, REPO, "Saved", "like any file", "", "B-saveplan"))
    d.add(d.arrow(f"M{X[0]} 104 L{X[0]} 317", id="B-a0"))
    d.add(n(1, YOU, "Lock plan", "one command", "amber", "B-lock"))
    d.add(n(1, SUP, "Locked copy", "read-only", "", "B-locked"))
    d.add(d.arrow(f"M{X[1]} 104 L{X[1]} 153", "amber", id="B-a1"))
    d.add(n(2, SUP, "Copy code", "no uploads", "", "B-copy"))
    d.add(n(2, SBX, "Workspace", "fresh copy", "", "B-ws"))
    d.add(d.arrow(f"M{X[2]} 197 L{X[2]} 234", id="B-a2"))
    d.add(n(3, SBX, "Codex", "builds", "", "B-codex"))
    d.add(n(4, SBX, "Your tests", "offline", "", "B-tests"))
    d.add(n(5, SBX, "Claude Code", "reviews", "", "B-claude"))
    for i in (2, 3, 4):
        d.add(d.arrow(f"M{X[i]+42} 257 L{X[i+1]-44} 257", id=f"B-s{i}"))
    d.add(n(6, SUP, "Sort", "each problem", "", "B-route"))
    d.add(d.arrow(f"M{X[5]+20} 234 L{X[6]-24} 199", id="B-a5"))
    d.add(d.arrow(f"M{X[6]} 197 L{X[6]} 290 L{X[3]} 290 L{X[3]} 280", "red", "fix round", X[6] + 8, 252, "start", id="B-fix"))
    d.add(n(6, YOU, "You decide", "if it stops", "amber", "B-rule"))
    d.add(d.arrow(f"M{X[6]} 153 L{X[6]} 106", "amber", id="B-a6"))
    d.add(n(7, SUP, "Check work", "= reviewed", "", "B-check"))
    d.add(n(7, REPO, "Saved", "with a receipt", "green", "B-save"))
    d.add(d.arrow(f"M{X[6]+42} 176 L{X[7]-44} 176", id="B-a7"))
    d.add(d.arrow(f"M{X[7]} 197 L{X[7]} 317", "green", id="B-a8"))
    d.add(n(8, REPO, "Joins build", "or opens a PR", "", "B-int"))
    d.add(d.arrow(f"M{X[7]+42} 340 L{X[8]-44} 340", id="B-a9"))
    d.add(n(9, REPO, "History", "problems found", "", "B-hist"))
    d.add(n(9, SUP, "Lesson draft", "repeats only", "", "B-draft"))
    d.add(n(9, YOU, "Approve", "the lesson", "amber", "B-approve"))
    d.add(d.arrow(f"M{X[8]+42} 340 L{X[9]-44} 340", id="B-a10"))
    d.add(d.arrow(f"M{X[9]} 317 L{X[9]} 199", id="B-a11"))
    d.add(d.arrow(f"M{X[9]} 153 L{X[9]} 106", "amber", id="B-a12"))
    d.add(d.arrow(f"M{X[9]} 104 L{X[9]} 116 L{X[1]} 116 L{X[1]} 106", "amber", "the next lock carries the lesson into later phases", (X[1] + X[5])/2, 130, id="B-back"))
    stl = f'<line class="tick" x1="{X[1]}" y1="404" x2="{X[9]}" y2="404"/>' + "".join(
        f'<circle class="dotp" cx="{x}" cy="404" r="3.5"/>' for x in X[1:])
    stl += d.text((X[1] + X[9])/2, 424, "each step is logged before and after it runs, where the AIs can't see it")
    d.add(d.g("B-log", stl))
    st = steps([
        (["B-h0", "B-plan", "B-a0", "B-saveplan"], "B-a0", "amber", "Plan", "You write the plan and save it to your repository like any other file."),
        (["B-h1", "B-lock", "B-a1", "B-locked"], "B-a1", "amber", "Lock", "You lock that version of the plan. buildctl won't run anything else."),
        (["B-h2", "B-copy", "B-a2", "B-ws", "B-log"], "B-a2", "cyan", "1 Copy", "buildctl puts a fresh copy of your code in the fenced workspace. It can't upload, and your personal AI settings are left out."),
        (["B-h3", "B-ws", "B-s2", "B-codex", "B-log"], "B-s2", "cyan", "2 Build", "Codex builds the phase from the instructions, the checks that define done, and any matching lessons."),
        (["B-h4", "B-codex", "B-s3", "B-tests", "B-log"], "B-s3", "cyan", "3 Test", "Your tests run with the network off. Codex didn't write them."),
        (["B-h5", "B-tests", "B-s4", "B-claude", "B-log"], "B-s4", "cyan", "4 Review", "Claude Code reads the changes, can't edit them, and lists the problems it finds."),
        (["B-h6", "B-claude", "B-a5", "B-route", "B-log"], "B-a5", "cyan", "5 Decide", "buildctl sorts each problem Claude Code listed. What happens next depends on how serious each one is."),
        (["B-h6", "B-route", "B-fix", "B-codex"], "B-fix", "red", "Fix round", "A serious problem that can be fixed goes back to Codex. The tests and the review run again, and the retry costs money."),
        (["B-h6", "B-route", "B-a6", "B-rule"], "B-a6", "amber", "You decide if it stops", "A problem that blocks the build, or a disagreement the AIs can't settle, stops everything and waits for you."),
        (["B-h7", "B-route", "B-a7", "B-check", "B-a8", "B-save", "B-log"], "B-a8", "green", "6 Save", "buildctl checks the files match what Claude Code reviewed, then saves them with a receipt."),
        (["B-h8", "B-save", "B-a9", "B-int", "B-log"], "B-a9", "cyan", "7 Hand over", "The saved work joins your build, or goes to GitHub as a pull request if you turned that on."),
        (["B-h9", "B-int", "B-a10", "B-hist", "B-a11", "B-draft"], "B-a11", "cyan", "Learn", "buildctl writes down the problems found. A problem that cost a paid fix in two phases becomes a lesson draft."),
        (["B-h9", "B-draft", "B-a12", "B-approve", "B-back", "B-lock"], "B-back", "amber", "You approve, then lock again", "The lesson reaches the AIs only after you approve it and lock the plan again. Every later phase then gets it."),
        (None, None, "cyan", "One phase, start to finish", "Every step above is written to the log before and after it runs, and the AIs can't see or change the log."),
    ])
    return d.svg(1120, 440, "One buildctl phase step by step, with one row each for you, buildctl, the fenced workspace, your repository and the log.", 720), st

# ---------- 4. With your existing project ----------
def existing():
    d = D("E")
    d.add(d.zone(20, 40, 320, 400, "Your repository today", id="E-repo"))
    d.add(d.box(36, 78, 288, 58, "Your code", ("the folders you already have",), id="E-code"))
    d.add(d.box(36, 150, 288, 58, "Your tests", ("the commands you already run",), id="E-tests"))
    d.add(d.box(36, 222, 288, 58, "Your branches", ("main, and anything else",), id="E-branches"))
    d.add(d.box(36, 294, 288, 58, "Your AI settings", ("AGENTS.md, CLAUDE.md, if you have them",), id="E-ai"))
    d.add(d.g("E-aileft", '<line class="x" x1="44" y1="372" x2="56" y2="384"/><line class="x" x1="56" y1="372" x2="44" y2="384"/>'
          + d.text(64, 383, "left out of the working copy", "al red", "start")))
    d.add(d.zone(400, 130, 300, 260, "What you add", "amber", id="E-add"))
    d.add(d.box(416, 164, 268, 66, "build.yaml", ("the phases, what each may change,", "and which tests must pass"), mono=True, id="E-yaml"))
    d.add(d.box(416, 242, 268, 56, "prompts/", ("instructions for each phase",), mono=True, id="E-prompts"))
    d.add(d.box(416, 310, 268, 56, "lessons/", ("approved lessons, as you go",), mono=True, id="E-lessons"))
    d.add(d.box(460, 414, 180, 44, "You lock the plan", kind="amber", id="E-lock", lock=True))
    d.add(d.arrow("M550 390 L550 412", "amber", id="E-alock"))
    d.add(d.zone(760, 40, 340, 440, "What buildctl does with it", id="E-does"))
    d.add(d.fence(780, 80, 300, 150, "Fenced copy, one per phase", "changes outside the allowed folders", id="E-fence"))
    d.add(d.text(798, 140, "never reach your repository", "s", "start"))
    d.add(d.box(798, 160, 264, 48, "Your tests, offline", ("they become the checks",), id="E-check"))
    d.add(d.box(780, 262, 300, 54, "build/phase-N", ("one branch per reviewed phase",), mono=True, id="E-phase"))
    d.add(d.receipt(1000, 250, id="E-receipt", w=80, h=40))
    d.add(d.box(780, 342, 300, 62, "The branch you chose", ("moves forward, or gets a pull request", "your team reviews"), id="E-target"))
    d.add(d.text(930, 440, "If that branch gained other commits,", "s"))
    d.add(d.text(930, 455, "buildctl stops instead of merging.", "s"))
    d.add(d.arrow("M326 100 L778 100", "", "your code and tests are copied in", 550, 92, id="E-acode"))
    d.add(d.arrow("M640 436 L740 436 L740 180 L778 180", "amber", "locked copy", 690, 428, id="E-aplan"))
    d.add(d.arrow("M930 230 L930 260", "green", "reviewed work", 938, 250, "start", id="E-asave"))
    d.add(d.arrow("M930 316 L930 340", "", id="E-amove"))
    d.add(d.arrow("M326 251 L360 251 L360 500 L750 500 L750 373 L778 373", "", "builds on the branch you name", 555, 494, id="E-abranch"))
    d.add(d.zone(20, 520, 1080, 44, "Kept outside your repository: the build's state, the log, spending and review reports", "purple", id="E-outside"))
    st = steps([
        (["E-repo", "E-code", "E-tests", "E-branches"], None, "cyan", "Start with the repository you have", "buildctl runs inside any Git repository. Nothing moves, and nothing gets converted."),
        (["E-add", "E-yaml", "E-prompts"], None, "amber", "Add a plan", "You add two things: build.yaml, which lists the phases, and a folder of instructions, one per phase. buildctl-discover can help you write them by talking it through with an AI you already use."),
        (["E-yaml", "E-fence", "E-code", "E-acode"], "E-acode", "cyan", "Each phase gets a fence", "For each phase, build.yaml names the folders it may change. The AIs work on a copy, and changes anywhere else never reach your repository."),
        (["E-tests", "E-acode", "E-check", "E-fence"], None, "cyan", "Your tests become the checks", "The commands you already run, such as your test suite, decide when a phase is done. They run with the network off, so tests that need a live database or another service won't work as they are."),
        (["E-ai", "E-aileft"], None, "red", "Your AI settings stay out", "If your repository has AGENTS.md or CLAUDE.md, they become part of the locked plan. They are left out of the working copy, and your personal AI settings never reach a build."),
        (["E-add", "E-alock", "E-lock", "E-aplan", "E-fence"], "E-aplan", "amber", "You lock it", "You commit the plan and lock that version. From then on, buildctl works only from its own locked copy."),
        (["E-branches", "E-abranch", "E-target"], "E-abranch", "cyan", "It builds on the branch you name", "You choose the branch buildctl builds on. The default is main. A separate branch, with pull requests turned on, keeps your team's work apart until they review it."),
        (["E-fence", "E-asave", "E-phase", "E-receipt"], "E-asave", "green", "Each phase is its own branch", "Reviewed work from each phase is saved to its own branch with a receipt you can check later."),
        (["E-phase", "E-amove", "E-target"], "E-amove", "cyan", "Your branch moves forward", "Your chosen branch moves forward, or a pull request opens for your team. If someone added commits to that branch in the meantime, buildctl stops instead of merging."),
        (["E-outside"], None, "purple", "Your repository stays clean", "The build's state, the log, spending and review reports live outside your repository. It gains only the plan, the instructions, lessons, decision records and the work itself."),
        (["E-add", "E-yaml"], None, "amber", "Change the plan later", "To add phases to a plan you've already locked, run buildctl-discover with --amend. Phases that have started stay as they are."),
        (None, None, "cyan", "With your existing project", "You keep your code, tests and branches. You add a plan, and buildctl builds each phase in a fenced copy and hands the reviewed work back on a branch you chose."),
    ])
    return d.svg(1120, 580, "How buildctl works with a repository you already have: you add a plan, your tests become the checks, and reviewed work comes back on a branch you choose.", 700), st

# ---------- 5. Code map ----------
def modules():
    d = D("D")
    d.add(d.zone(20, 20, 1080, 96, "Entry points"))
    d.add(d.box(420, 48, 260, 52, "buildctl CLI", ("buildctl.py, every command",), id="D-cli"))
    d.add(d.box(40, 48, 230, 52, "buildctl-ui", ("reads state, acts via the CLI",), id="D-ui"))
    d.add(d.box(840, 42, 240, 64, "buildctl-discover, -drafts", ("MCP server and release writer;", "import buildctl as a library"), id="D-side"))
    d.add(d.arrow("M270 74 L418 74", "", "runs buildctl", 344, 66, id="D-auicli"))
    d.add(d.arrow("M838 74 L682 74", "", "imports", 760, 66, id="D-aside"))
    rows = [(150, [("Plan + config", ("phases.py, validation",), "D-plan"), ("Trust", ("trust, governance, kernel digest",), "D-trust"), ("State", ("state, audit, budget, levers",), "D-state")]),
            (276, [("Agents", ("agents, codex, claude, skills",), "D-agents"), ("Gates", ("gates, generated",), "D-gates"), ("Review", ("review, specialists, debate",), "D-review")]),
            (400, [("Sandbox", ("isolation, safety",), "D-sbx"), ("Git + receipts", ("git, evidence",), "D-git"), ("Lessons + history", ("lesson_delivery, lesson_drafting,", "project_history"), "D-lessons")])]
    for y, items in rows:
        for x, (t, s, i) in zip([140, 440, 740], items):
            k = "fencebx" if t == "Sandbox" else ("purple" if t == "State" else "")
            d.add(d.box(x, y, 220, 60, t, s, kind=k, id=i))
    d.add(d.arrow("M550 100 L550 148", "", "drives", 558, 128, "start", id="D-a1"))
    d.add(d.arrow("M500 100 L270 148", id="D-a2"))
    d.add(d.arrow("M600 100 L830 148", id="D-a3"))
    d.add(d.arrow("M250 336 L250 398", "cyan", "every AI call", 242, 372, "end", id="D-a4"))
    d.add(d.arrow("M470 336 L470 368 L330 368 L330 398", "cyan", "every test command", 400, 362, id="D-a5"))
    d.add(d.arrow("M550 336 L550 398", "", "checks changed paths", 558, 378, "start", id="D-a6"))
    d.add(d.arrow("M850 274 L850 258 L300 258 L300 274", "", "reviewers are AI calls too", 575, 254, id="D-a7"))
    d.add(d.arrow("M960 430 L1010 430 L1010 238 L200 238 L200 274", "amber", "matching lessons into the prompts", 575, 232, id="D-a9"))
    d.add(d.arrow("M740 430 L662 430", "", "history refs", 701, 422, id="D-a8"))
    d.add(d.zone(130, 486, 970, 70, "Read-only views for the console", id="D-readz"))
    d.add(d.box(440, 500, 220, 44, "inspect, phaseview, cost_report", (), tsize=12, id="D-read"))
    d.add(d.arrow("M110 100 L110 522 L438 522", "", "imports to read state", 300, 540, id="D-a11"))
    st = steps([
        (["D-cli", "D-a1", "D-a2", "D-a3", "D-plan", "D-trust", "D-state"], "D-a1", "cyan", "The command line runs everything", "buildctl.py holds every command. It loads the plan through phases.py, checks the lock through trust.py, and owns the state files."),
        (["D-agents", "D-a4", "D-sbx"], "D-a4", "cyan", "Every AI call goes through the sandbox", "agents.py builds the Codex and Claude Code commands. isolation.py runs each one under sandbox-exec on macOS or bubblewrap on Linux."),
        (["D-gates", "D-a5", "D-sbx"], "D-a5", "cyan", "So does every test command", "gates.py runs the acceptance commands and generated-file rebuilds through the same sandbox, with the network off."),
        (["D-gates", "D-a6", "D-git"], "D-a6", "cyan", "Changed paths are checked", "Before anything is committed, the changed files are compared with the phase's allowed paths and the locked files."),
        (["D-review", "D-a7", "D-agents"], "D-a7", "cyan", "Reviewers are AI calls too", "Review, specialist review and debate turns all run through agents.py."),
        (["D-lessons", "D-a9", "D-agents"], "D-a9", "amber", "Lessons reach the prompts", "lesson_delivery.py picks the approved lessons that match a phase's files and adds them to the builder's and reviewer's prompts."),
        (["D-lessons", "D-a8", "D-git"], "D-a8", "cyan", "History lives in git", "Project history and receipts are stored as git refs beside your branches, with one history ref per machine."),
        (["D-lessons", "D-state"], None, "purple", "Lessons share the state lock", "Lesson commands take the same lock as a build, and drafting calls count against the daily spending cap."),
        (["D-ui", "D-auicli", "D-cli"], "D-auicli", "cyan", "The console acts through the CLI", "buildctl-ui changes nothing directly. Every action it offers runs a buildctl command."),
        (["D-ui", "D-a11", "D-read", "D-readz"], "D-a11", "cyan", "It reads through read-only views", "inspect.py, phaseview.py and cost_report.py turn the state files into what the console shows."),
        (["D-side", "D-aside", "D-cli"], "D-aside", "cyan", "Helper packages", "buildctl-discover and buildctl-drafts import buildctl as a library. They sit outside the locked fingerprint, so updating them needs no new lock."),
        (None, None, "cyan", "The code map", "The sandbox module is the only way out for AI calls and test commands, and only the supervisor writes state."),
    ])
    return d.svg(1120, 570, "buildctl's modules for contributors: the CLI drives config, trust and state; AI calls and test commands go through the sandbox; lessons and history sit on git.", 700), st

VIEWS = [("loop", "One build, start to finish", loop), ("zones", "Who can touch what", zones),
         ("time", "One phase, step by step", overtime), ("existing", "With your existing project", existing),
         ("modules", "Code map, for contributors", modules)]


# ---------- receipt lines, one per step ----------
RC = {
 "loop": {"sub": "One build, two phases", "foot": [("steps", "23"), ("phases", "2"), ("fix rounds", "1"), ("lessons", "1")],
  "lines": [("plan locked", "3f9a2c1", "PHASE 1"), ("copy", "no network"), ("build", "Codex"), ("tests", "12 passed"),
   ("review", "1 serious"), ("decide", "fix round, paid"), ("build", "the fix"), ("tests", "12 passed"), ("review", "0 serious"),
   ("decide", "move on"), ("save", "receipt 2b7c9e0"), ("hand over", "phase-1 branch"),
   ("history", "1 problem", "AFTER PHASE 1"), ("lesson draft", "no tools"), ("you", "approved"), ("lesson 1", "in the plan"),
   ("copy", "with lesson 1", "PHASE 2"), ("build", "Codex"), ("tests", "14 passed"), ("review", "0 serious"),
   ("decide", "move on"), ("save", "receipt 8d41e07"), ("hand over", "phase-2 branch")]},
 "zones": {"sub": "Who can touch what", "foot": [("steps", "14"), ("your calls", "5")],
  "lines": [("plan", "you write it"), ("lock", "you"), ("copy", "fenced, offline"), ("Codex gets", "plan + lessons"),
   ("tests", "network off"), ("Claude Code", "read only"), ("stops for", "you"), ("save", "reviewed only"),
   ("log", "out of AI reach"), ("upload", "your choice"), ("lesson draft", "from repeats"), ("lesson", "you approve"),
   ("console", "via commands"), ("AIs", "inside the fence")]},
 "time": {"sub": "One phase, step by step", "foot": [("steps", "14"), ("phases", "1")],
  "lines": [("plan", "saved to repo"), ("lock", "you"), ("copy", "fenced"), ("build", "Codex"), ("tests", "offline"),
   ("review", "Claude Code"), ("decide", "sort problems"), ("fix round", "back to Codex"), ("stop?", "you decide"),
   ("save", "receipt 2b7c9e0"), ("hand over", "branch or PR"), ("learn", "history"), ("lesson", "you approve"),
   ("logged", "every step")]},
 "existing": {"sub": "With your existing project", "foot": [("steps", "12"), ("files moved", "0")],
  "lines": [("repository", "as it is"), ("add", "build.yaml"), ("fence", "allowed folders"), ("checks", "your tests"),
   ("AI settings", "kept out"), ("lock", "you"), ("branch", "main"), ("phase branch", "+ receipt"),
   ("main", "moves forward"), ("build state", "outside repo"), ("new phases", "amend the plan"),
   ("kept", "code, tests, branches")]},
 "modules": {"sub": "Code map, for contributors", "foot": [("steps", "12"), ("way out", "1")],
  "lines": [("buildctl.py", "every command"), ("isolation.py", "the sandbox"), ("gates.py", "tests, sandboxed"),
   ("changed paths", "checked"), ("agents.py", "reviewers too"), ("lesson_delivery", "into prompts"),
   ("history", "git refs"), ("lessons", "state lock"), ("buildctl-ui", "via commands"), ("views", "read only"),
   ("helpers", "outside loop"), ("AI and tests", "sandbox only")]},
}

CSS = r"""
:root{color-scheme:dark;--bg:#0b1120;--panel:#101a2e;--line:#253553;--ink:#e8eefc;--ink2:#b3c0da;--ink3:#8a98b6;
--cyan:#22b8f0;--fence:#4cc3ee;--red:#ff6b6f;--green:#2fd58a;--purple:#a98bff;--amber:#f5a524;--paper:#f3ead7;--paperInk:#3a2f1c;
--sans:"Inter","Helvetica Neue",Helvetica,Arial,sans-serif;--mono:"JetBrains Mono","SF Mono",Menlo,Consolas,monospace}
/* layout: tabs, then one stage per view (diagram left, caption panel right); stacks under 900px */
::selection{background:rgba(245,165,36,.35);color:var(--ink)}
body{background:var(--bg);color:var(--ink);font-family:var(--sans);font-size:16px}
.wrap{max-width:1220px;margin:0 auto;padding-block:36px 56px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
.brand{display:flex;align-items:center;gap:clamp(12px,2vw,20px);margin:0 0 28px}
.tile{width:clamp(56px,8vw,84px);aspect-ratio:134/126;border-radius:22%;padding:clamp(3px,.5vw,5px);background:linear-gradient(135deg,var(--cyan),#a259ff);flex:none}
.tile div{width:100%;height:100%;border-radius:17%;background:var(--bg);display:grid;place-items:center}
.tile svg{width:56%;fill:none;stroke:#fff;stroke-width:7;stroke-linecap:round;stroke-linejoin:round}
.word{font:900 clamp(44px,7vw,86px)/.95 var(--sans);letter-spacing:-.035em}
.word span{background:linear-gradient(90deg,var(--cyan),#a259ff);-webkit-background-clip:text;background-clip:text;color:transparent}
.tagline{font:600 clamp(10px,1.2vw,13px)/1 var(--sans);letter-spacing:.24em;text-transform:uppercase;color:var(--ink2);margin-top:10px}
h1{font-size:clamp(26px,3.4vw,38px);font-weight:800;letter-spacing:-.02em;margin:0 0 12px;text-wrap:balance}
.lede{color:var(--ink2);font-size:17px;line-height:1.55;margin:0 0 8px;max-width:64ch}
.hint{color:var(--ink3);font-size:14px;margin:0}
.hintrow{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin:0 0 22px}
button.narr{display:inline-flex;align-items:center;gap:8px}
button.narr svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round;stroke-linecap:round}
button.narr .w{opacity:.35} button.narr[aria-pressed="true"]{border-color:var(--amber);color:var(--amber)} button.narr[aria-pressed="true"] .w{opacity:1}
button.narr[hidden]{display:none}
.tabs{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}
.tabs a{color:var(--ink2);text-decoration:none;border:1.5px solid var(--line);border-radius:8px;padding:9px 14px;font-size:15px;font-weight:600;background:var(--panel)}
.tabs a:hover{color:var(--ink);border-color:#3b5580}
.tabs a[aria-current="true"]{color:var(--bg);background:var(--ink);border-color:var(--ink)}
.tabs a:focus-visible,button:focus-visible{outline:2px solid var(--amber);outline-offset:2px}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;color:var(--ink3);font-size:13.5px;margin:0 0 18px}
.legend span{display:inline-flex;align-items:center;gap:8px}
.legend svg{width:26px;height:12px}
.stage{display:grid;grid-template-columns:minmax(0,1fr) 310px;gap:18px;align-items:start}
figure{margin:0;border:1.5px solid var(--line);border-radius:12px;background:#0d1628;padding:12px;overflow-x:auto;scrollbar-color:#3b5580 transparent}
figure svg{display:block;width:100%;min-width:var(--minw);height:auto}
.side{display:flex;flex-direction:column;gap:0;min-width:0;position:sticky;top:12px}
.panel{border:1.5px solid var(--line);border-radius:12px;background:var(--panel);padding:20px;display:flex;flex-direction:column;gap:12px;min-width:0}
.meta{display:flex;justify-content:space-between;gap:10px;font-size:13.5px;color:var(--ink3);font-variant-numeric:tabular-nums}
.meta .tag{color:var(--amber);font-weight:600}
.track{height:3px;background:var(--line);border-radius:2px;overflow:hidden}
.track i{display:block;height:100%;width:0;background:var(--ink2)}
.step{font-size:25px;font-weight:800;letter-spacing:-.015em;line-height:1.15;text-wrap:balance}
.cap{font-size:16.5px;line-height:1.55;color:var(--ink2);min-height:6.4em}
.tone-amber .step{color:var(--amber)} .tone-green .step{color:var(--green)} .tone-red .step{color:var(--red)} .tone-cyan .step{color:var(--ink)} .tone-purple .step{color:var(--purple)}
.dots{display:flex;flex-wrap:wrap;gap:0}
.dots button{width:24px;height:24px;padding:0;border:0;background:transparent;cursor:pointer;display:grid;place-items:center}
.dots button::before{content:"";width:9px;height:9px;border-radius:50%;border:1.5px solid #4a6390}
.dots button[aria-current="true"]::before{background:var(--ink);border-color:var(--ink)}
.dots button:hover::before{border-color:var(--ink2)}
.controls{display:flex;gap:8px}
button.ctl{font:600 15px var(--sans);color:var(--ink);background:#15223b;border:1.5px solid #34507c;border-radius:8px;padding:10px 14px;cursor:pointer;min-height:44px}
button.ctl:hover{border-color:var(--ink2)}
.view[hidden]{display:none!important}
@media (max-width:900px){.stage{grid-template-columns:1fr}.side{position:static}.cap{min-height:0}.roll{height:200px}}
@media (max-width:640px){.tabs{flex-wrap:nowrap;overflow-x:auto;margin-inline:-16px;padding-inline:16px;scrollbar-width:none}.tabs a{white-space:nowrap}.legend{font-size:13px}.lede{font-size:16px}}

/* the printer: paper rises out of a slot, one line per step, tears off at the end */
.printer{margin-top:14px;position:relative}
.roll{height:clamp(200px,30vh,300px);overflow:hidden;display:flex;flex-direction:column;justify-content:flex-end;padding:0 14px;
 -webkit-mask-image:linear-gradient(to bottom,transparent 0,#000 56px);mask-image:linear-gradient(to bottom,transparent 0,#000 56px)}
.paper{background:var(--paper);color:var(--paperInk);font:500 12px/1.5 var(--mono);padding:14px 14px 10px;
 box-shadow:0 10px 24px -14px rgba(0,0,0,.7),inset 0 -14px 14px -14px rgba(58,47,28,.25);transform-origin:50% 100%;will-change:transform;font-variant-numeric:tabular-nums}
.paper::selection,.paper *::selection{background:rgba(58,47,28,.22);color:var(--paperInk)}
.paper .hd1{font:700 15px/1.2 var(--sans);letter-spacing:-.01em;text-align:center}
.paper .hd2,.paper .hd3{text-align:center;color:#6b5a37;font-size:11px}
.paper .rule{border-top:1.5px dashed #b9a982;margin:8px 0 6px}
.paper .sec{font-weight:700;font-size:10.5px;letter-spacing:.14em;margin:8px 0 2px;color:#6b5a37}
.paper .ln{display:flex;align-items:baseline;gap:6px;padding:0 4px;margin:0 -4px;border-radius:2px;transition:background-color 1.6s cubic-bezier(.16,1,.3,1)}
.paper .ln .k{white-space:nowrap}
.paper .ln .f{flex:1;min-width:8px;border-bottom:1.5px dotted #b9a982;transform:translateY(-3px)}
.paper .ln .v{white-space:nowrap;font-weight:700}
.paper .ln.now{background:rgba(245,165,36,.28);transition:none}
.paper .tot .k,.paper .tot .v{font-weight:700;text-transform:uppercase;letter-spacing:.06em}
.paper .bars{display:block;width:100%;height:30px;margin:8px 0 4px}
.paper .bars rect{fill:var(--paperInk)}
.paper.torn{-webkit-mask:conic-gradient(from -45deg at bottom,#0000,#000 1deg 89deg,#0000 90deg) 50% / 12px 100%;
 mask:conic-gradient(from -45deg at bottom,#0000,#000 1deg 89deg,#0000 90deg) 50% / 12px 100%;padding-bottom:16px}
.mouth{position:relative;height:22px;border-radius:7px;background:linear-gradient(#1c2a45,#121c31);border:1.5px solid #34507c;display:flex;align-items:center;padding:0 12px;gap:10px}
.mouth .slot{flex:1;height:3px;border-radius:2px;background:#05080f;box-shadow:0 1px 0 rgba(255,255,255,.06)}
.mouth .led{width:7px;height:7px;border-radius:50%;background:#2a3b5c;transition:background-color .2s}
.printer.busy .led{background:var(--green);box-shadow:0 0 0 3px rgba(47,213,138,.18)}
.rcbar{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:10px;min-height:44px}
.rcnote{font-size:13px;color:var(--ink3)}
button.save[hidden]{display:none}
@media (prefers-reduced-motion:reduce){.paper .ln{transition:none}}
/* svg */
svg .bx{fill:#13203a;stroke:#34507c;stroke-width:1.5;transition:fill .35s,stroke .35s}
svg .bx.amber{fill:#2a1f0c;stroke:#c68519} svg .bx.green{fill:#0d2a20;stroke:var(--green)} svg .bx.purple{fill:#1c1638;stroke:var(--purple)}
svg .bx.fencebx{fill:#0d2232;stroke:var(--fence)}
svg .t{fill:var(--ink);font:600 13px var(--sans)} svg .t.mono{font-family:var(--mono);font-weight:500}
svg .s{fill:var(--ink2);font:400 11.5px var(--sans)} svg .s2{fill:var(--ink2);font:400 12.5px var(--sans)}
svg .zone{fill:rgba(16,26,46,.6);stroke:var(--line);stroke-width:1.5}
svg .zone.purple{fill:rgba(169,139,255,.06);stroke:#6f5ccc} svg .zone.amber{fill:rgba(245,165,36,.04);stroke:#7a5414}
svg .zl{fill:var(--ink3);font:700 13px var(--sans)} svg .zl.amber{fill:var(--amber)} svg .zl.purple{fill:var(--purple)} svg .zl.fence{fill:var(--fence)}
svg .rail{fill:rgba(76,195,238,.05);stroke:var(--fence);stroke-width:1.6} svg .rail+.rail{fill:none;stroke-width:1;opacity:.7}
svg .post{fill:var(--fence)}
svg .railc{fill:none;stroke:var(--fence);stroke-width:1.6} svg .postl{stroke:var(--fence);stroke-width:3.5;stroke-linecap:round}
svg .railh{stroke:var(--fence);stroke-width:1;opacity:.6}
svg .lock path{stroke:var(--amber);stroke-width:1.6} svg .lock rect{fill:var(--amber)}
svg .slip{fill:var(--paper);stroke:#cbbf9f;stroke-width:1}
svg .slipT{fill:var(--paperInk);font:700 12px var(--mono)} svg .slipS{fill:#6b5a37;font:500 10px var(--sans)}
svg .ar{fill:none;stroke:#8796b5;stroke-width:1.6} svg .ar.dash{stroke-dasharray:6 5}
svg .ar.amber{stroke:var(--amber)} svg .ar.green{stroke:var(--green);stroke-width:2.2} svg .ar.cyan{stroke:var(--cyan)} svg .ar.purple{stroke:var(--purple)} svg .ar.red{stroke:var(--red)}
svg .al{fill:var(--ink2);font:500 11.5px var(--sans)}
svg .al.amber{fill:var(--amber)} svg .al.green{fill:var(--green)} svg .al.cyan{fill:var(--cyan)} svg .al.purple{fill:var(--purple)} svg .al.red{fill:var(--red)}
svg .x{stroke:var(--red);stroke-width:2.2;stroke-linecap:round}
svg .lane{fill:rgba(16,26,46,.5);stroke:var(--line);stroke-width:1}
svg .lane.fence{fill:rgba(76,195,238,.05)} svg .lane.purple{fill:rgba(169,139,255,.05)} svg .lane.amber{fill:rgba(245,165,36,.04)}
svg .hd{fill:var(--ink);font:600 12.5px var(--sans)}
svg .tick{stroke:var(--purple);stroke-width:1.5} svg .dotp{fill:var(--purple)}
svg .ring{fill:none;stroke:#34507c;stroke-width:2} svg .chev{fill:#4a6a9a} svg .gp{fill:none;stroke:#4a5d80;stroke-width:1.4}
svg .big{fill:var(--ink);font:800 38px var(--sans);letter-spacing:-.03em}
svg .chipr{fill:#2a1f0c;stroke:var(--amber);stroke-width:1.5} svg .chipt{fill:var(--amber);font:700 12px var(--sans)}
svg .dot{fill:var(--ink);stroke:var(--bg);stroke-width:2}
svg .el{transition:opacity .45s cubic-bezier(.16,1,.3,1)}
svg.dim .el{opacity:.26} svg.dim .el.lit{opacity:1}
svg .el.hide{opacity:0} svg .el.hide.lit{opacity:1}
@media (prefers-reduced-motion:reduce){svg .el,svg .bx{transition:none}}
"""

ENGINE = r"""
(function(){
const reduce=window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const MOVE=1300;
const holdFor=s=>Math.min(9000,Math.max(3200,s.cap.split(/\s+/).length*290));
const synth=window.speechSynthesis||null;
const N={on:false,voice:null,
  pick(){if(!synth)return; const vs=synth.getVoices().filter(v=>/^en(-|_|$)/i.test(v.lang)); if(!vs.length)return;
    const score=v=>(/premium|enhanced|natural|neural/i.test(v.name)?4:0)+(/en[-_]US/i.test(v.lang)?2:0)+(/samantha|ava|allison|aria|jenny|google us/i.test(v.name)?1:0)+(v.localService?1:0);
    this.voice=vs.sort((a,b)=>score(b)-score(a))[0];},
  aud:new Audio(),
  say(text,done,view,k){const src=(typeof CLIPS!=="undefined")&&CLIPS[view]&&CLIPS[view][k]; this.stop();
    let fired=false; const fin=()=>{if(!fired){fired=true;done&&done();}};
    if(src){const a=this.aud; a.src=src; a.onended=fin; a.onerror=()=>this.tts(text,fin); a.play().catch(()=>this.tts(text,fin)); return;}
    this.tts(text,fin);},
  tts(text,done){if(!synth){done&&done();return;} synth.cancel(); const u=new SpeechSynthesisUtterance(speakable(text)); if(this.voice)u.voice=this.voice; u.rate=1; u.pitch=1;
    let fired=false; const fin=()=>{if(!fired){fired=true;done&&done();}}; u.onend=fin; u.onerror=fin; synth.speak(u);},
  stop(){if(synth)synth.cancel(); this.aud.pause();}};
function speakable(t){return t.replace(/buildctl-(discover|drafts|ui)/g,"build control $1").replace(/buildctl/g,"build control")
  .replace(/\.py\b/g,"").replace(/build\.yaml/g,"build dot yaml").replace(/AGENTS\.md/g,"agents M D").replace(/CLAUDE\.md/g,"Claude M D")
  .replace(/--amend/g,"amend").replace(/sandbox-exec/g,"sandbox exec").replace(/_/g," ").replace(/\//g," ")
  .replace(/\bAIs\b/g,"A.I.s").replace(/\bAI\b/g,"A.I.").replace(/\bCLI\b/g,"C L I").replace(/\bMCP\b/g,"M C P").replace(/\bPR\b/g,"pull request");}
if(synth){N.pick(); synth.onvoiceschanged=()=>N.pick();}

let DL=null; try{window.claude&&window.claude.use&&window.claude.use("downloads").then(d=>{DL=d;document.querySelectorAll(".paper.torn").forEach(p=>{const b=document.getElementById(p.id.replace("-paper","-save"));if(b)b.hidden=!DL;});}).catch(()=>{});}catch(_){}
function Printer(view,R,steps,title){
  const paper=document.getElementById(view+"-paper"), box=document.getElementById(view+"-printer"), save=document.getElementById(view+"-save");
  let n=-1, torn=false, tearT=null, busyT=null;
  const el=(tag,cls,txt)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e;};
  const stamp=()=>{const d=new Date(),p=x=>String(x).padStart(2,"0");return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate())+"  "+p(d.getHours())+":"+p(d.getMinutes());};
  const row=(k,v,cls)=>{const r=el("div","ln"+(cls?" "+cls:""));r.append(el("span","k",k),el("span","f"),el("span","v",v));return r;};
  function header(){paper.replaceChildren(el("div","hd1","buildctl"),el("div","hd2",R.sub),el("div","hd3","example receipt  "+stamp()),el("div","rule"));}
  function line(k){const L=R.lines[k]; const out=[]; if(L[2])out.push(el("div","sec",L[2])); const r=row(L[0],L[1]); r.dataset.k=k; out.push(r); return out;}
  function bars(){const NS="http://www.w3.org/2000/svg",s=document.createElementNS(NS,"svg");s.setAttribute("class","bars");s.setAttribute("viewBox","0 0 200 30");s.setAttribute("preserveAspectRatio","none");
    let x=0,h=0; for(const c of view)h=(h*31+c.charCodeAt(0))>>>0; while(x<200){h=(h*1103515245+12345)>>>0;const w=1+(h>>>16)%3;const r=document.createElementNS(NS,"rect");r.setAttribute("x",x);r.setAttribute("y",0);r.setAttribute("width",w);r.setAttribute("height",30);s.appendChild(r);x+=w+1+((h>>>8)%3);} return s;}
  function footer(){return [el("div","rule"),...R.foot.map(([k,v])=>row(k,v,"tot")),bars(),el("div","hd3","every step is in the log")];}
  function mark(k){paper.querySelectorAll(".ln.now").forEach(e=>e.classList.remove("now")); const r=paper.querySelector('.ln[data-k="'+k+'"]'); if(r){r.classList.add("now"); void r.offsetWidth; requestAnimationFrame(()=>r.classList.remove("now"));}}
  function feed(nodes){const before=paper.offsetHeight; paper.append(...nodes); const dy=paper.offsetHeight-before;
    box.classList.add("busy"); clearTimeout(busyT); busyT=setTimeout(()=>box.classList.remove("busy"),420);
    if(!reduce&&dy>0)paper.animate([{transform:"translateY("+dy+"px)"},{transform:"translateY(0)"}],{duration:Math.min(700,260+dy*4),easing:"steps("+Math.max(4,Math.round(dy/4))+",end)"});}
  function tear(anim){if(torn)return; torn=true; paper.classList.add("torn"); save.hidden=!DL;
    if(anim&&!reduce)paper.animate([{transform:"translateY(0) rotate(0)"},{transform:"translateY(-14px) rotate(-1.4deg)"},{transform:"translateY(-8px) rotate(-.8deg)"}],{duration:900,easing:"cubic-bezier(.16,1,.3,1)",fill:"forwards"});}
  function rebuild(k){clearTimeout(tearT); paper.getAnimations().forEach(a=>a.cancel()); torn=false; paper.classList.remove("torn"); save.hidden=true;
    header(); for(let j=0;j<=k;j++)paper.append(...line(j)); n=k; if(k===steps.length-1){paper.append(...footer()); tear(false);} }
  function render(k,seq){
    if(seq&&k===n+1&&!torn){clearTimeout(tearT); feed(line(k)); n=k; mark(k);
      if(k===steps.length-1)tearT=setTimeout(()=>{feed(footer()); setTimeout(()=>tear(true),reduce?0:600);},reduce?0:900); return;}
    if(seq&&k===0&&n===steps.length-1&&!reduce){const old=paper.animate([{transform:getComputedStyle(paper).transform==="none"?"none":getComputedStyle(paper).transform,opacity:1},{transform:"translateY(-90px) rotate(-4deg)",opacity:0}],{duration:520,easing:"cubic-bezier(.5,0,.75,0)",fill:"forwards"});
      old.onfinish=()=>{old.cancel(); clearTimeout(tearT); torn=false; paper.classList.remove("torn"); save.hidden=true; header(); n=-1; feed(line(0)); n=0; mark(0);}; return;}
    rebuild(k); mark(k);}
  function text(){const W=34,pad=(k,v)=>k+" "+".".repeat(Math.max(2,W-k.length-v.length-2))+" "+v; const out=["buildctl",R.sub,"example receipt  "+stamp(),"-".repeat(W)];
    R.lines.forEach(L=>{if(L[2])out.push("",L[2]);out.push(pad(L[0],L[1]));}); out.push("-".repeat(W)); R.foot.forEach(([k,v])=>out.push(pad(k.toUpperCase(),v))); out.push("","every step is in the log",""); return out.join("\n");}
  save.onclick=()=>{if(!DL)return; const t=save.textContent; DL.save({filename:"buildctl-receipt-"+view+".txt",data:new Blob([text()],{type:"text/plain"})}).then(()=>{save.textContent="Saved";setTimeout(()=>save.textContent=t,2200);}).catch(()=>{});};
  return {render};
}
function Walk(view,key,steps,R){
  const P=Printer(view,R,steps);
  const svg=document.getElementById("svg"+key), $=s=>document.getElementById(view+"-"+s);
  const dot=svg.querySelector(".dot"), fig=svg.closest("figure"), panel=$("panel");
  let i=0,t=0,last=null,playing=false,active=false,spoken=true;
  const dots=$("dots");
  steps.forEach((s,k)=>{const b=document.createElement("button");b.type="button";b.setAttribute("aria-label","Step "+(k+1)+": "+s.title);b.onclick=()=>{user();go(k);};dots.appendChild(b);});
  function user(){playing=false;$("play").textContent="Play";panel.setAttribute("aria-live","polite");}
  function show(k,seq){
    const s=steps[k]; P.render(k,!!seq);
    svg.querySelectorAll(".el.lit").forEach(e=>e.classList.remove("lit"));
    const lit=[];
    if(s.lit){svg.classList.add("dim");s.lit.forEach(id=>{const e=document.getElementById(id);if(e){e.classList.add("lit");lit.push(e);}});}
    else svg.classList.remove("dim");
    panel.className="panel tone-"+(s.tone||"cyan");
    $("count").textContent="Step "+(k+1)+" of "+steps.length;
    $("tag").textContent=s.tag||"";
    $("step").textContent=s.title; $("cap").textContent=s.cap;
    [...dots.children].forEach((b,j)=>b.setAttribute("aria-current",j===k?"true":"false"));
    dot.style.opacity=0;
    if(N.on&&active){spoken=false;const me=k;N.say(s.title+". "+s.cap,()=>{if(i===me)spoken=true;},view,k);} else spoken=true;
    if(fig.scrollWidth>fig.clientWidth+4&&lit.length){
      let x0=1e9,x1=-1e9; lit.forEach(e=>{try{const b=e.getBBox();x0=Math.min(x0,b.x);x1=Math.max(x1,b.x+b.width);}catch(_){}});
      const vb=svg.viewBox.baseVal, sc=svg.clientWidth/vb.width, mid=((x0+x1)/2)*sc;
      fig.scrollTo({left:Math.max(0,mid-fig.clientWidth/2),behavior:reduce?"auto":"smooth"});
    }
  }
  function go(k,seq){const p=i;i=(k+steps.length)%steps.length;t=(reduce||!playing)?MOVE:0;show(i,seq!==false&&(i===p+1||(p===steps.length-1&&i===0)));}
  function tick(ts){
    const s=steps[i];
    if(last!==null&&playing&&active){t+=ts-last; if(t>MOVE+(N.on?1400:holdFor(s))+(i===steps.length-1?2600:0)&&spoken){go(i+1);}}
    last=ts;
    if(s.move&&t<MOVE+500){const p=document.getElementById(s.move+"-p"); if(p){const L=p.getTotalLength(),f=Math.min(1,t/MOVE),e=1-Math.pow(1-f,4),q=p.getPointAtLength(L*e);
      dot.setAttribute("cx",q.x);dot.setAttribute("cy",q.y);dot.style.opacity=1;}}
    else dot.style.opacity=0;
    $("bar").style.width=(100*(i+Math.min(1,t/(MOVE+holdFor(s))))/steps.length)+"%";
    requestAnimationFrame(tick);
  }
  $("prev").onclick=()=>{user();go(i-1);}; $("next").onclick=()=>{user();go(i+1);};
  $("play").onclick=()=>{playing=!playing;$("play").textContent=playing?"Pause":"Play";panel.setAttribute("aria-live",playing?"off":"polite");};
  show(0); requestAnimationFrame(tick);
  return {start(){active=true;playing=!reduce;$("play").textContent=playing?"Pause":"Play";panel.setAttribute("aria-live",playing?"off":"polite");go(0,false);},
          stop(){active=false;playing=false;N.stop();}, prev(){user();go(i-1);}, next(){user();go(i+1);}, again(){show(i);}};
}
const W={}; VIEWS.forEach(v=>W[v.id]=Walk(v.id,v.key,v.steps,v.rc));
const ids=VIEWS.map(v=>v.id); let cur=null;
function route(){
  let v=location.hash.slice(1); if(!ids.includes(v))v=ids[0];
  ids.forEach(n=>{document.getElementById("v-"+n).hidden=n!==v;document.querySelector('.tabs a[href="#'+n+'"]').setAttribute("aria-current",n===v?"true":"false");});
  Object.entries(W).forEach(([n,w])=>n===v?w.start():w.stop()); cur=v;
}
document.addEventListener("keydown",e=>{if(e.altKey||e.metaKey||e.ctrlKey)return; if(e.key==="ArrowRight"){W[cur].next();e.preventDefault();} if(e.key==="ArrowLeft"){W[cur].prev();e.preventDefault();}});
window.addEventListener("hashchange",route); route();
const nb=document.getElementById("narr");
nb.onclick=()=>{N.on=!N.on; nb.setAttribute("aria-pressed",N.on);
  nb.querySelector("span").textContent=N.on?"Narration on":"Turn on narration";
  if(N.on){N.pick(); W[cur].again();} else N.stop();};
})();
"""

def stage(view, svgm):
    return f"""<section class="view" id="v-{view}" hidden><div class="stage"><figure>{svgm}</figure>
<div class="side"><div class="panel" id="{view}-panel" aria-live="off">
<div class="meta"><span id="{view}-count">Step 1</span><span class="tag" id="{view}-tag"></span></div>
<div class="track"><i id="{view}-bar"></i></div>
<div class="step" id="{view}-step"></div><div class="cap" id="{view}-cap"></div>
<div class="dots" id="{view}-dots"></div>
<div class="controls"><button class="ctl" type="button" id="{view}-prev">Back</button><button class="ctl" type="button" id="{view}-play">Pause</button><button class="ctl" type="button" id="{view}-next">Next</button></div>
</div>
<div class="printer" id="{view}-printer" aria-label="Example receipt for this view">
<div class="roll"><div class="paper" id="{view}-paper"></div></div>
<div class="mouth" aria-hidden="true"><span class="slot"></span><span class="led"></span></div>
<div class="rcbar"><span class="rcnote">Example receipt. It prints as the steps play.</span><button class="ctl save" type="button" id="{view}-save" hidden>Save receipt</button></div>
</div></div></div></section>"""

LEGEND = """<div class="legend">
<span><svg viewBox="0 0 26 12"><rect x="1" y="1" width="24" height="10" rx="2" fill="#2a1f0c" stroke="#f5a524" stroke-width="1.5"/></svg>your decision</span>
<span><svg viewBox="0 0 26 12"><line x1="0" y1="6" x2="26" y2="6" stroke="#4cc3ee" stroke-width="1.5"/><rect x="5" y="1" width="3" height="10" fill="#4cc3ee"/><rect x="17" y="1" width="3" height="10" fill="#4cc3ee"/></svg>the fence the AIs work inside</span>
<span><svg viewBox="0 0 26 12"><line x1="0" y1="6" x2="26" y2="6" stroke="#2fd58a" stroke-width="2.2"/></svg>reviewed work going into your repository</span>
<span><svg viewBox="0 0 26 12"><rect x="3" y="1" width="20" height="10" fill="#f3ead7"/></svg>a receipt you can check later</span>
<span><svg viewBox="0 0 26 12"><line x1="0" y1="6" x2="26" y2="6" stroke="#a98bff" stroke-width="1.5"/></svg>the log, outside the AIs' reach</span>
</div>"""

def clips():
    import base64, os
    here = os.path.dirname(os.path.abspath(__file__))
    m = json.load(open(os.path.join(here, "voice", "clips.json")))
    return json.dumps({v: ["data:audio/mpeg;base64," + base64.b64encode(open(os.path.join(here, f), "rb").read()).decode() for f in fs] for v, fs in m.items()})

def build():
    views = []; sections = []
    for vid, label, fn in VIEWS:
        svgm, st = fn()
        key = svgm.split('id="svg', 1)[1].split('"', 1)[0]
        assert len(RC[vid]["lines"]) == len(st), vid
        views.append({"id": vid, "key": key, "steps": st, "rc": RC[vid]})
        sections.append(stage(vid, svgm))
    tabs = "".join(f'<a href="#{v}">{E(l)}</a>' for v, l, _ in VIEWS)
    page = f"""<title>How buildctl Works</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@500;700&display=swap">
<style>{CSS}</style>
<div class="wrap">
<header class="brand"><div class="tile" aria-hidden="true"><div><svg viewBox="0 0 74 60"><path d="M8 10 L30 30 L8 50 M38 52 H66"/></svg></div></div>
<div><div class="word" role="img" aria-label="buildctl">build<span>ctl</span></div><div class="tagline">A supervisor for agent-built software</div></div></header>
<h1>How it works</h1>
<p class="lede">buildctl is an open-source tool that has AI agents build software in small phases. Codex writes each phase inside a fenced-off copy of your code. Your tests and a second AI, Claude Code, check the work, and buildctl saves only what passed. You decide where it stops to ask you.</p>
<div class="hintrow"><p class="hint">Each view plays on its own. Use Back and Next, the step dots, or the arrow keys to go at your own pace.</p>
<button class="ctl narr" id="narr" type="button" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z"/><path class="w" d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/></svg><span>Turn on narration</span></button></div>
<nav class="tabs" aria-label="Views">{tabs}</nav>
{LEGEND}
{"".join(sections)}
</div>
<script>const VIEWS={json.dumps(views)};const CLIPS={clips()};{ENGINE}</script>
"""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(page)
    return len(page)

if __name__ == "__main__":
    print(build())
