"""Builds big_model.ipynb from big_look.py, describe_train.py and make_rulebook.py, so there is one source for the code.
usage: build_big.py        (run it again after changing one of those files)
"""
import json, os
H = os.path.dirname(os.path.abspath(__file__)); read = lambda *p: open(os.path.join(H, *p), encoding="utf-8").read()
md = lambda s: dict(cell_type="markdown", metadata={}, source=s.strip("\n").splitlines(True))
code = lambda s: dict(cell_type="code", metadata={}, execution_count=None, outputs=[], source=s.strip("\n").splitlines(True))

cells = [
    md("""
# How good is a big open picture model on our videos?

Nothing is trained here. A much bigger model than the one on the laptop (35 billion numbers instead of 2) looks at the same moments, and we count how often it is right.

**Before you press Run All**
1. Right side, *Session options*: Accelerator = **GPU T4 x2**, Internet = **On**.
2. *Add Input*: the same **private** dataset as last time (the `data` folder with `videos` and `sheets`).

**Then:** *Save Version* > *Save & Run All (Commit)*. It runs in the background, so you can close the browser.

**At the end:** open the finished version, tab *Output*, and download **`big_results.zip`**.

If it stops half way: add this notebook's own last output as an input and run again. Finished moments are skipped.
"""),
    code("""
!pip install -q av "transformers==5.27.1" openpyxl
import glob, os, shutil, subprocess, sys, time
CARDS = len(subprocess.run("nvidia-smi -L", shell=True, capture_output=True, text=True).stdout.strip().splitlines()); print("graphics cards:", CARDS)
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
assert CARDS == 2, "Set Accelerator to 'GPU T4 x2' on the right side, then run again"
W, FRAMES, BIG = "/kaggle/working", "/tmp/frames", "/tmp/big"; OUT = f"{W}/big"; os.makedirs(OUT, exist_ok=True); os.makedirs(BIG, exist_ok=True)
mp4 = glob.glob("/kaggle/input/**/*.mp4", recursive=True); xls = glob.glob("/kaggle/input/**/*.xlsx", recursive=True)
print(len(mp4), "videos,", len(xls), "sheets"); assert mp4 and xls, "Add the private dataset with the data folder (Add Input)"
VIDEOS, SHEETS = os.path.commonpath(mp4), os.path.commonpath(xls)
for f in glob.glob("/kaggle/input/**/big/answers.jsonl", recursive=True): shutil.copy(f, OUT); print("going on from an earlier run")
print("free disk in /tmp:", round(shutil.disk_usage("/tmp").free / 1e9), "GB"); assert shutil.disk_usage("/tmp").free > 32e9, "Not enough disk for the model"
"""),
    md("## 1. The code"),
    code("%%writefile make_rulebook.py\n" + read("make_rulebook.py")),
    code("%%writefile describe_train.py\n" + read("describe_train.py")),
    code("%%writefile big_look.py\n" + read("big_look.py")),
    md("## 2. The model's program (1 minute if the ready one works, else about 26 minutes to build it) and the model itself (23 GB)"),
    code("""
TAG = "b13368"; GIT = "https://github.com/ggml-org/llama.cpp"
os.environ["LD_LIBRARY_PATH"] = ":".join(["/tmp/llama", "/usr/local/nvidia/lib64", "/usr/local/cuda/lib64", os.environ.get("LD_LIBRARY_PATH", "")])
fetch = subprocess.Popen([sys.executable, "-c", f"from huggingface_hub import hf_hub_download as d; [d('unsloth/Qwen3.6-35B-A3B-GGUF', f, local_dir='{BIG}') for f in ('mmproj-F16.gguf', 'Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf')]"], stdout=subprocess.DEVNULL, stderr=open("/tmp/fetch.log", "w"))

def works(p):
    if not p or not os.path.exists(p): return False
    r = subprocess.run([p, "--list-devices"], capture_output=True, text=True); t = r.stdout + r.stderr; print(t[-700:]); return r.returncode == 0 and t.count("CUDA") >= 2
def find(d): return next((f for f in glob.glob(d + "/**/llama-server", recursive=True) if os.path.isfile(f)), None)

os.makedirs("/tmp/llama", exist_ok=True)
for f in (f"llama-{TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz", f"cudart-llama-{TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz"):
    r = subprocess.run(f"curl -fsSL --retry 3 -o /tmp/{f} {GIT}/releases/download/{TAG}/{f} && tar -xzf /tmp/{f} -C /tmp/llama", shell=True, capture_output=True, text=True); print(f, "ok" if r.returncode == 0 else r.stderr[-300:])
SERVER = find("/tmp/llama")
if SERVER: os.environ["LD_LIBRARY_PATH"] = ":".join(sorted({os.path.dirname(f) for f in glob.glob("/tmp/llama/**/*.so*", recursive=True)} | {os.path.dirname(SERVER)}) + [os.environ["LD_LIBRARY_PATH"]]); os.chmod(SERVER, 0o755)
if not works(SERVER):
    print("the ready program does not run here, building it (about 26 minutes)", flush=True); t0 = time.time()
    build = f'''set -e
rm -rf /tmp/src; git clone -q --depth 1 -b {TAG} {GIT} /tmp/src
[ -e /usr/local/nvidia/lib64/libcuda.so ] && ln -sf /usr/local/nvidia/lib64/libcuda.so /usr/local/cuda/lib64/libcuda.so || true
cmake -S /tmp/src -B /tmp/src/build -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=75 -DCMAKE_PREFIX_PATH=/usr/local/nvidia -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
cmake --build /tmp/src/build --target llama-server -j $(nproc)'''
    r = subprocess.run(["bash", "-c", build], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"}); print((r.stdout + r.stderr)[-1500:]); print(round((time.time() - t0) / 60), "minutes")
    SERVER = find("/tmp/src/build"); os.environ["LD_LIBRARY_PATH"] = ":".join([os.path.dirname(SERVER or "/tmp"), "/usr/local/nvidia/lib64", "/usr/local/cuda/lib64"]); assert works(SERVER), "The model's program does not run, see the messages above"
print("program ready:", SERVER)
"""),
    md("## 3. One picture per second, with a close-up of the worker (about 12 minutes, the model downloads meanwhile)"),
    code("""
t0 = time.time(); ps = [subprocess.Popen(f"set -o pipefail; CUDA_VISIBLE_DEVICES={i} {sys.executable} -u describe_train.py pictures '{VIDEOS}' '{SHEETS}' {FRAMES} --part {i} --parts {CARDS} 2>&1 | grep --line-buffered -v -i -E 'warn|it/s|deprecat'", shell=True, executable="/bin/bash") for i in range(CARDS)]
for p in ps: p.wait()
n = len(glob.glob(FRAMES + "/*/done")); print(n, "videos ready,", round((time.time() - t0) / 60), "minutes"); assert n >= len(xls), "Some videos failed, see the messages above"
assert fetch.wait() == 0, "The download failed: " + open("/tmp/fetch.log").read()[-1500:]
MODEL, EYES = BIG + "/Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf", BIG + "/mmproj-F16.gguf"; print("model:", round(os.path.getsize(MODEL) / 1e9, 1), "GB")
def big(what, more=""):
    r = subprocess.run(f"{sys.executable} -u big_look.py {what} {SERVER} {MODEL} {EYES} {OUT} {more}", shell=True); assert r.returncode == 0, "This step failed, see the messages above"
"""),
    md("## 4. Does it see the pictures? Then a short trial with 6 real moments"),
    code("""
big("quick"); big("ask", f"--sheets '{SHEETS}' --frames {FRAMES} --max 6")
"""),
    md("## 5. All moments (the long step, it stops by itself after 9.5 hours)"),
    code("""
big("ask", f"--sheets '{SHEETS}' --frames {FRAMES} --hours 9.5")
"""),
    md("## 6. The score"),
    code("""
big("report", f"--sheets '{SHEETS}'")
shutil.make_archive(f"{W}/big_results", "zip", OUT); print("Download big_results.zip:", round(os.path.getsize(f"{W}/big_results.zip") / 1e6, 1), "MB")
"""),
]
nb = dict(cells=cells, nbformat=4, nbformat_minor=5, metadata=dict(kernelspec=dict(display_name="Python 3", language="python", name="python3"), language_info=dict(name="python"), accelerator="GPU"))
for i, c in enumerate(cells): c["id"] = f"cell{i}"
json.dump(nb, open(os.path.join(H, "big_model.ipynb"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for c in cells:                                            # every plain Python cell must at least compile
    s = "".join(c["source"])
    if c["cell_type"] == "code": compile("\n".join(l for l in s.splitlines() if not l.startswith(("!", "%%"))), c["id"], "exec")
print("big_model.ipynb written,", len(cells), "cells")
