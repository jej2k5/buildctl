"""Records the narration clips on the host with Kokoro-82M (voice af_heart). Not run inside phases.

Needs a Python with kokoro, soundfile and numpy, plus espeak-ng and ffmpeg. Records only clips whose
caption text changed, then rewrites voice/clips.json.
"""
import json, subprocess, sys, hashlib, os
import numpy as np, soundfile as sf
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
import diagrams as gen3
from kokoro import KPipeline
speakable = gen3.speakable
p = KPipeline(lang_code='a', repo_id='hexgrad/Kokoro-82M')
out = {}
os.makedirs("voice", exist_ok=True)
for vid, _, fn in gen3.VIEWS:
    _, steps = fn()
    out[vid] = []
    for i, s in enumerate(steps):
        text = speakable(s["title"] + ". " + s["cap"])
        h = hashlib.sha1(text.encode()).hexdigest()[:10]
        mp3 = f"voice/{vid}-{i:02d}-{h}.mp3"
        if not os.path.exists(mp3):
            audio = np.concatenate([a for _, _, a in p(text, voice="af_heart", speed=1.0)])
            sf.write("/tmp/buildctl-voice.wav", audio, 24000)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "/tmp/buildctl-voice.wav", "-ac", "1", "-b:a", "40k", mp3], check=True)
        out[vid].append(mp3)
    print(vid, len(steps), flush=True)
json.dump(out, open("voice/clips.json", "w"), indent=1)

# Drop clips no caption uses any more.
keep = {os.path.basename(f) for fs in out.values() for f in fs}
for f in os.listdir("voice"):
    if f.endswith(".mp3") and f not in keep:
        os.remove(os.path.join("voice", f)); print("removed", f)
