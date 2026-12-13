"""Draws the "How buildctl works" page: five animated walks with narration and a printing receipt.

Hand-made input for milestone 0.5.2. Phase 55 adapts it for the site (see docs/ROADMAP.md).
"""
import argparse
import hashlib
import html
import json
import math
import re
from pathlib import Path

E = html.escape
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ui/buildctl_ui/web/docs/how-it-works/index.html"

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
        return (f'<svg id="svg{self.k}" viewBox="0 0 {w} {h}" class="minw-{minw}" role="img" aria-label="{E(label)}">{defs}'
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

def speakable(text: str) -> str:
    text = re.sub(r"buildctl-(discover|drafts|ui)", r"build control \1", text)
    text = text.replace("buildctl", "build control")
    text = re.sub(r"\.py\b", "", text)
    text = text.replace("build.yaml", "build dot yaml")
    text = text.replace("AGENTS.md", "agents M D").replace("CLAUDE.md", "Claude M D")
    text = text.replace("--amend", "amend").replace("sandbox-exec", "sandbox exec")
    text = text.replace("_", " ").replace("/", " ")
    text = re.sub(r"\bAIs\b", "A.I.s", text)
    text = re.sub(r"\bAI\b", "A.I.", text)
    text = re.sub(r"\bCLI\b", "C L I", text)
    text = re.sub(r"\bMCP\b", "M C P", text)
    return re.sub(r"\bPR\b", "pull request", text)


def build():
    views = []
    sections = []
    for vid, _, fn in VIEWS:
        svgm, st = fn()
        key = svgm.split('id="svg', 1)[1].split('"', 1)[0]
        assert len(RC[vid]["lines"]) == len(st), vid
        for index, step in enumerate(st):
            spoken = speakable(step["title"] + ". " + step["cap"])
            digest = hashlib.sha1(spoken.encode("utf-8")).hexdigest()[:10]
            step["spoken"] = spoken
            step["clip"] = f"voice/{vid}-{index:02d}-{digest}.mp3"
        views.append({"id": vid, "key": key, "steps": st, "rc": RC[vid]})
        sections.append(stage(vid, svgm))
    tabs = "".join(f'<a href="#{v}">{E(l)}</a>' for v, l, _ in VIEWS)
    data = E(json.dumps(views), quote=False)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>How buildctl works</title>
<link rel="stylesheet" href="walks.css">
<script src="walks.js" defer></script>
</head>
<body>
<div class="wrap">
<header class="brand"><div class="tile" aria-hidden="true"><div><svg viewBox="0 0 74 60"><path d="M8 10 L30 30 L8 50 M38 52 H66"/></svg></div></div>
<div><div class="word" role="img" aria-label="buildctl">build<span>ctl</span></div><div class="tagline">A supervisor for agent-built software</div></div></header>
<a class="manual-link" href="../#how-it-works">Back to the manual</a>
<h1>How it works</h1>
<p class="lede">buildctl is an open-source tool that has AI agents build software in small phases. Codex writes each phase inside a fenced-off copy of your code. Your tests and a second AI, Claude Code, check the work, and buildctl saves only what passed. You decide where it stops to ask you.</p>
<div class="hintrow"><p class="hint">Each view plays on its own. Use Back and Next, the step dots, or the arrow keys to go at your own pace.</p>
<button class="ctl narr" id="narr" type="button" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z"/><path class="w" d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/></svg><span>Turn on narration</span></button></div>
<nav class="tabs" aria-label="Views">{tabs}</nav>
{LEGEND}
{"".join(sections)}
</div>
<div id="walk-data" hidden>{data}</div>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check that the page matches a fresh build")
    args = parser.parse_args()
    page = build().encode("utf-8")
    if args.check:
        if not OUT.is_file() or OUT.read_bytes() != page:
            print("Diagram page is out of date. Run python docs/diagrams/diagrams.py.")
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(page)
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(page)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
