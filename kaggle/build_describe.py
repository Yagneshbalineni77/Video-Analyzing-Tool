"""Builds describe.ipynb from describe_train.py and make_rulebook.py, so there is one source for the code.
usage: build_describe.py        (run it again after changing one of those files)
"""
import json, os
H = os.path.dirname(os.path.abspath(__file__)); read = lambda *p: open(os.path.join(H, *p), encoding="utf-8").read()
md = lambda s: dict(cell_type="markdown", metadata={}, source=s.strip("\n").splitlines(True))
code = lambda s: dict(cell_type="code", metadata={}, execution_count=None, outputs=[], source=s.strip("\n").splitlines(True))

cells = [
    md("""
# Activity descriptions: teach a picture model the team's own words

**Before you press Run All**
1. Right side, *Session options*: Accelerator = **GPU T4 x2**, Internet = **On**.
2. *Add Input*: the same **private** dataset as last time (the `data` folder with `videos` and `sheets`).

**Then:** *Save Version* > *Save & Run All (Commit)*. It runs in the background, so you can close the browser.

**At the end:** open the finished version, tab *Output*, and download **`describe_results.zip`**.

If it stops half way: add this notebook's own last output as an input and run again. Finished tests are skipped.
"""),
    code("""
!pip install -q av "transformers==5.27.1" "peft==0.21.2" openpyxl
# Kaggle's copy of torchao (0.10) is too old for peft and stops the training; it is not needed
!pip uninstall -q -y torchao
import torch, transformers, peft, glob, os, shutil, subprocess, sys, time
print("torch", torch.__version__, "| transformers", transformers.__version__, "| peft", peft.__version__, "| graphics cards:", [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])
assert torch.cuda.is_available(), "No GPU: set Accelerator to 'GPU T4 x2' on the right side, then run again"
CARDS = torch.cuda.device_count(); W, FRAMES = "/kaggle/working", "/tmp/frames"; OUT = f"{W}/describe"; os.makedirs(OUT, exist_ok=True)
mp4 = glob.glob("/kaggle/input/**/*.mp4", recursive=True); xls = glob.glob("/kaggle/input/**/*.xlsx", recursive=True)
print(len(mp4), "videos,", len(xls), "sheets"); assert mp4 and xls, "Add the private dataset with the data folder (Add Input)"
VIDEOS, SHEETS = os.path.commonpath(mp4), os.path.commonpath(xls)
for f in glob.glob("/kaggle/input/**/describe/hidden_*.json", recursive=True): shutil.copy(f, OUT)      # continue from an earlier, unfinished run
for d in glob.glob("/kaggle/input/**/describe/addon", recursive=True): shutil.copytree(d, OUT + "/addon", dirs_exist_ok=True)
for d in glob.glob("/kaggle/input/**/describe/check", recursive=True): shutil.copytree(d, OUT + "/check", dirs_exist_ok=True)
print("already finished:", sorted(os.listdir(OUT)) or "nothing")

def on_every_card(cmd):                                    # one process per graphics card, output shown live; stops the notebook if one fails
    ps = [subprocess.Popen(f"set -o pipefail; CUDA_VISIBLE_DEVICES={i} {sys.executable} -u {cmd} --part {i} --parts {CARDS} 2>&1 | grep --line-buffered -v -i -E 'warn|it/s|deprecat'", shell=True, executable="/bin/bash") for i in range(CARDS)]
    for p in ps: p.wait()
"""),
    md("## 1. The code"),
    code("%%writefile make_rulebook.py\n" + read("make_rulebook.py")),
    code("%%writefile describe_train.py\n" + read("describe_train.py")),
    md("## 2. Does everything work here? (2 to 3 minutes, with noise instead of pictures)"),
    code("""
shutil.rmtree("/tmp/quick", ignore_errors=True); on_every_card(f'describe_train.py quick "{VIDEOS}" "{SHEETS}" /tmp/quick /tmp/quick')
n = len(glob.glob("/tmp/quick/ready_*/adapter_model.safetensors")); print(n, "of", CARDS, "graphics cards work"); assert n == CARDS, "The quick check failed, see the messages above"
"""),
    md("## 3. One picture per second, with a close-up of the worker (about 12 minutes)"),
    code("""
t0 = time.time(); on_every_card(f'describe_train.py pictures "{VIDEOS}" "{SHEETS}" {FRAMES}')
n = len(glob.glob(FRAMES + "/*/done")); print(n, "videos ready,", round((time.time() - t0) / 60), "minutes"); assert n >= len(xls), "Some videos failed, see the messages above"
"""),
    md("## 4. A short trial with the real pictures, so that a problem shows now and not after hours"),
    code("""
t0 = time.time(); TRIAL = "/tmp/trial"; shutil.rmtree(TRIAL, ignore_errors=True)
on_every_card(f'describe_train.py fold "{VIDEOS}" "{SHEETS}" {FRAMES} {TRIAL} --max 10 --epochs 1')
n = len(glob.glob(TRIAL + "/hidden_*.json")); print(n, "trial tests ready,", round((time.time() - t0) / 60), "minutes"); assert n == 4, "The trial failed, see the messages above"
"""),
    md("## 5. Tests on hidden jobs (the long step)"),
    code("""
t0 = time.time(); on_every_card(f'describe_train.py fold "{VIDEOS}" "{SHEETS}" {FRAMES} {OUT}')
print(round((time.time() - t0) / 60), "minutes")
!python -u describe_train.py report "{VIDEOS}" "{SHEETS}" {FRAMES} {OUT}
"""),
    md("## 6. The add-on for the laptop, trained on all jobs"),
    code("""
!CUDA_VISIBLE_DEVICES=0 python -u describe_train.py final "{VIDEOS}" "{SHEETS}" {FRAMES} {OUT} 2>&1 | grep --line-buffered -v -i -E 'warn|it/s|deprecat'
assert os.path.exists(OUT + "/addon/adapter_model.safetensors"), "The final step failed, see the messages above"
shutil.make_archive(f"{W}/describe_results", "zip", OUT); print("Download describe_results.zip:", round(os.path.getsize(f"{W}/describe_results.zip") / 1e6), "MB")
"""),
]
nb = dict(cells=cells, nbformat=4, nbformat_minor=5, metadata=dict(kernelspec=dict(display_name="Python 3", language="python", name="python3"), language_info=dict(name="python"), accelerator="GPU"))
for i, c in enumerate(cells): c["id"] = f"cell{i}"
json.dump(nb, open(os.path.join(H, "describe.ipynb"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for c in cells:                                            # every plain Python cell must at least compile
    s = "".join(c["source"])
    if c["cell_type"] == "code": compile("\n".join(l for l in s.splitlines() if not l.startswith(("!", "%%"))), c["id"], "exec")
print("describe.ipynb written,", len(cells), "cells")
