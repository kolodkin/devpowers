import json, logging, os, sys, warnings
warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)
# The bundled espeak data path is broken on macOS; use the Homebrew copy when there is one.
BREW_ESPEAK = "/opt/homebrew/lib/libespeak-ng.1.dylib"
if os.path.exists(BREW_ESPEAK):
    import espeakng_loader
    espeakng_loader.get_library_path = lambda: BREW_ESPEAK
    espeakng_loader.get_data_path = lambda: "/opt/homebrew/share/espeak-ng-data"
import numpy as np
import soundfile as sf
from kokoro import KPipeline

SR = 24000
LEAD = 0.4   # seconds after a scene starts before its line begins
TAIL = 0.4   # a line must end this long before its scene ends
SPEED = float(os.environ.get("KOKORO_SPEED", "1.08"))
pipe = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")

def speak(text, voice):
    return np.concatenate([a for _, _, a in pipe(text, voice=voice, speed=SPEED)])

def render_script(voice, script_path, out):
    segs = json.load(open(script_path))
    total = segs[-1]["start"] + segs[-1]["dur"]
    track = np.zeros(int(SR * total), dtype=np.float32)
    for s in segs:
        audio = speak(s["text"], voice)
        secs = len(audio) / SR
        fit = "ok" if secs <= s["dur"] - TAIL else "TOO LONG"
        print(f'{s["scene"]:<24} start {s["start"]:>5}  dur {s["dur"]:>4}  spoken {secs:5.1f}  {fit}')
        start = int(SR * (s["start"] + LEAD))
        end = min(len(track), start + len(audio))
        track[start:end] += audio[: end - start]
    sf.write(out, track, SR)
    print("wrote", out)

if __name__ == "__main__":
    voice = sys.argv[1]
    if sys.argv[2] == "--script":
        render_script(voice, sys.argv[3], sys.argv[4])
    else:
        sf.write(sys.argv[2], speak(" ".join(sys.argv[3:]), voice), SR)
        print("wrote", sys.argv[2])
