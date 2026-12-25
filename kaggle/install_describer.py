"""Installs the picture model on the laptop: the add-on from Kaggle is built into the 8-bit model, y = W x becomes y = W x + B (A x).

usage: install_describer.py <folder with addon and check from describe_results.zip> <score of the whole tool on hidden videos, in %>
       needs models\\qwen3-vl-2b-int8  (Hugging Face: OpenVINO/Qwen3-VL-2B-Instruct-int8-ov, 2.5 GB)
Writes models\\describer, then compares its answers with the 12 that Kaggle gave. It is only installed if they agree.

Do not use the 4-bit version (int4, "AWQ"): it keeps some layers in another scale, so the add-on gives nonsense. With the scale
corrected it still answered VA for all 12 examples. The 8-bit version agrees with Kaggle on all 12 categories.
"""
import json, os, re, shutil, sys, time
import cv2, numpy as np, openvino as ov, openvino.opset13 as op
from safetensors import safe_open

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); BASE, NEW = (os.path.join(ROOT, "models", n) for n in ("qwen3-vl-2b-int8", "describer"))
sys.path[:0] = [os.path.join(ROOT, "app", "engine"), os.path.join(ROOT, "kaggle")]; PART = "openvino_language_model"


def build(addon, out):
    with safe_open(addon, "np") as f: W = {re.sub(r"^base_model\.model\.", "", k): f.get_tensor(k) for k in f.keys()}
    m = ov.Core().read_model(f"{BASE}\\{PART}.xml"); done, info = 0, m.get_rt_info(["nncf", "weight_compression", "awq"]).value if m.has_rt_info(["nncf", "weight_compression", "awq"]) else None
    assert str(info) != "True", "this model was compressed with AWQ, see the note at the top"
    for o in list(m.get_ops()):
        r = re.search(r"(model\.language_model\.layers\.\d+\.(?:self_attn|mlp)\.\w+)/ov_ext::linear/MatMul", o.get_friendly_name())
        if not r or o.get_type_name() != "MatMul": continue
        A, B = W.pop(r[1] + ".lora_A.weight"), W.pop(r[1] + ".lora_B.weight"); y = o.output(0); to = list(y.get_target_inputs())
        s = op.add(y, op.matmul(op.matmul(o.input_value(0), op.constant(A.astype(np.float32)), False, True), op.constant(B.astype(np.float32)), False, True))
        for i in to: i.replace_source_output(s.output(0))
        done += 1
    assert done and not W, f"{done} layers built in, {len(W)} parts of the add-on have no place"
    os.makedirs(out); ov.save_model(m, f"{out}\\{PART}.xml", compress_to_fp16=True)
    for f in os.listdir(BASE):
        if not f.startswith(PART + ".") and os.path.isfile(f"{BASE}\\{f}"): shutil.copy2(f"{BASE}\\{f}", out)
    print(done, "layers built in", flush=True)

def check(folder, out):
    import describe
    C = json.load(open(folder + r"\check\check.json", encoding="utf-8")); d = describe.Describer(None, "", "Other", None, out); same = words = 0; t = []
    for c in C:
        q = describe.question(c["process"], c["gap"]); assert re.sub(r"<ov_genai_image_\d>", "<|vision_start|><|image_pad|><|vision_end|>", q) == c["prompt"], "the question is not the one from training"
        t0 = time.time(); a = d.answer([cv2.imread(f"{folder}\\check\\{n}")[:, :, ::-1] for n in c["pictures"]], q).strip(); t.append(time.time() - t0)
        k, s = describe.understand(a); k2, s2 = describe.understand(c["says"]); same += k == k2; words += s == s2; print(f"  {'same' if s == s2 else 'near' if k == k2 else 'DIFF'}  {k} {s}  |  Kaggle: {k2} {s2}", flush=True)
    print(f"same category {same}, same words {words} of {len(C)}, {np.mean(t[1:]):.1f} s per answer"); return same >= .9 * len(C)

if __name__ == "__main__":
    src, score = sys.argv[1], float(sys.argv[2]); tmp = NEW + "_new"
    if os.path.exists(tmp): shutil.rmtree(tmp)
    build(src + r"\addon\adapter_model.safetensors", tmp)
    if not check(src, tmp): sys.exit("NOT INSTALLED: the laptop's answers differ from Kaggle's. The attempt is in " + tmp)
    json.dump(dict(score=score, source=os.path.basename(os.path.abspath(src)), base="Qwen3-VL-2B int8"), open(tmp + r"\describer.json", "w"))
    old = NEW + "_before"
    if os.path.exists(NEW): os.rename(NEW, old)
    os.rename(tmp, NEW); print("installed in", NEW, "(the one before is in " + old + ")" if os.path.exists(old) else "")
