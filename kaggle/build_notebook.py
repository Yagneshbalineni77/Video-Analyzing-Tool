"""Builds train.ipynb from features_gpu.py, train_actions.py and make_rulebook.py, so there is one source for the code.
usage: build_notebook.py        (run it again after changing any of those files)
"""
import json, os
H = os.path.dirname(os.path.abspath(__file__)); read = lambda *p: open(os.path.join(H, *p), encoding="utf-8").read()
md = lambda s: dict(cell_type="markdown", metadata={}, source=s.strip("\n").splitlines(True))
code = lambda s: dict(cell_type="code", metadata={}, execution_count=None, outputs=[], source=s.strip("\n").splitlines(True))

cells = [
    md("""
# Video activity analysis: VA / ENVA / NVA training

**Before you press Run All**
1. Right side, *Session options*: Accelerator = **GPU T4 x2**, Internet = **On**.
2. *Add Input*: your **private** dataset with the `data` folder (`videos` and `sheets`).

**Then:** *Save Version* > *Save & Run All (Commit)*. It runs in the background, so you can close the browser.

**At the end:** open the finished version, tab *Output*, and download **`results.zip`**. The weights and all scores are inside.

If it stops half way: add this notebook's own last output as an input and run again. Finished videos and finished tests are skipped.
"""),
    code("""
!pip install -q av "transformers==5.27.1" openpyxl
import torch, transformers, glob, os, shutil, subprocess, sys, time
print("torch", torch.__version__, "| transformers", transformers.__version__, "| graphics cards:", [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])
assert torch.cuda.is_available(), "No GPU: set Accelerator to 'GPU T4 x2' on the right side, then run again"
CARDS = torch.cuda.device_count()
W = "/kaggle/working"; FEAT, RAW, OUT = f"{W}/feat", f"{W}/feat_raw", f"{W}/out"
mp4 = [f for f in glob.glob("/kaggle/input/**/*.mp4", recursive=True)]; xls = glob.glob("/kaggle/input/**/*.xlsx", recursive=True)
print(len(mp4), "videos,", len(xls), "sheets"); assert mp4 and xls, "Add the private dataset with the data folder (Add Input)"
VIDEOS, SHEETS = os.path.commonpath(mp4), os.path.commonpath(xls)
for d in ("feat", "feat_raw", "out"):                      # continue from an earlier, unfinished run if its output was added as input
    os.makedirs(f"{W}/{d}", exist_ok=True)
    for f in glob.glob(f"/kaggle/input/**/{d}/*.npz", recursive=True):
        if not os.path.exists(f"{W}/{d}/{os.path.basename(f)}"): shutil.copy(f, f"{W}/{d}/")

def on_every_card(cmd):                                    # one process per graphics card, output shown live
    ps = []
    for i in range(CARDS): ps.append(subprocess.Popen(f"CUDA_VISIBLE_DEVICES={i} {sys.executable} -u {cmd} --part {i} --parts {CARDS} 2>&1 | grep --line-buffered -v -i warn", shell=True, executable="/bin/bash"))
    for p in ps: p.wait()
"""),
    md("## 1. The code"),
    code("%%writefile make_rulebook.py\n" + read("make_rulebook.py")),
    code("%%writefile features_gpu.py\n" + read("features_gpu.py")),
    code("%%writefile train_actions.py\n" + read("train_actions.py")),
    md("## 2. Videos to numbers (the long step)"),
    code("""
t0 = time.time()
on_every_card(f'features_gpu.py "{VIDEOS}" {FEAT}')
on_every_card(f'features_gpu.py "{VIDEOS}" {RAW} --raw')    # the sideways videos once more, not turned, to measure what turning brings
n = len(glob.glob(FEAT + "/*.vis.npz")); print(n, "videos ready,", round((time.time() - t0) / 60), "minutes"); assert n >= len(xls), "Some videos failed, see the messages above"
"""),
    md("## 3. Test six versions on hidden videos"),
    code("""
t0 = time.time()
on_every_card(f'train_actions.py test {FEAT} {RAW} "{SHEETS}" {OUT}')
print(round((time.time() - t0) / 60), "minutes")
"""),
    md("## 4. Report, honest confidence and final weights"),
    code("""
!python -u train_actions.py finish {FEAT} {RAW} "{SHEETS}" {OUT} --seeds 5
assert os.path.exists(f"{OUT}/final_model.pt"), "The final step failed, see the messages above"
shutil.make_archive(f"{W}/results", "zip", OUT); print("Download results.zip:", round(os.path.getsize(f"{W}/results.zip") / 1e6, 1), "MB")
"""),
]
nb = dict(cells=cells, nbformat=4, nbformat_minor=5, metadata=dict(kernelspec=dict(display_name="Python 3", language="python", name="python3"), language_info=dict(name="python"), accelerator="GPU"))
for i, c in enumerate(cells): c["id"] = f"cell{i}"
json.dump(nb, open(os.path.join(H, "train.ipynb"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for c in cells:                                            # every plain Python cell must at least compile
    s = "".join(c["source"])
    if c["cell_type"] == "code": compile("\n".join(l for l in s.splitlines() if not l.startswith(("!", "%%"))), c["id"], "exec")
print("train.ipynb written,", len(cells), "cells")
