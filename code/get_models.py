"""Downloads the public models into models\\ and prepares the person detector. Only needed once.

    python code\\get_models.py                  SigLIP 2, DINOv2 and RT-DETR v2, about 0.5 GB
    python code\\get_models.py --text           also the text part of SigLIP 2, for code\\zeroshot2.py
    python code\\get_models.py --describer      also Qwen3-VL 2B in 8 bit, 2.5 GB, for kaggle\\install_describer.py

Files that are already there are skipped. Nothing is sent anywhere except the download requests.
"""
import hashlib
import os
import shutil
import subprocess
import sys

from huggingface_hub import hf_hub_download, snapshot_download

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "..", "models")
SIG = "onnx-community/siglip2-base-patch16-224-ONNX"
FILES = {                                                # name here: (where from, file there, SHA-256 of the version this was built with)
    "sig_vision.onnx": (SIG, "onnx/vision_model.onnx", "c0573e3f4140c3a7c4e9cc5912bd6b26a033b46a6a8e8af26cbea262b163bcad"),
    "dino.onnx": ("onnx-community/dinov2-small-ONNX", "onnx/model.onnx", "6266c3cd72db6953cecdcbfeab9422a9f783d96f1a4e296ba70ffbac43b54a18"),
}
TEXT = {
    "sig_text.onnx": (SIG, "onnx/text_model_int8.onnx", "3a0603d3a00c05a80a6ded4743c16aaac7b1e62cdcc7e362e7ce418659b96400"),
    "sig_tok.json": (SIG, "tokenizer.json", "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322"),
}


def get(name, repo, file, want):
    to = os.path.join(MODELS, name)
    if os.path.exists(to):
        return print(f"{name}: already here")
    print(f"{name}: downloading from {repo}", flush=True)
    path = hf_hub_download(repo, file)
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != want:
            sys.exit(f"{name}: the file is not the version this was built with, so it was not installed.")
    shutil.copyfile(path, to + ".new")
    os.replace(to + ".new", to)


if __name__ == "__main__":
    os.makedirs(MODELS, exist_ok=True)
    for name, source in {**FILES, **(TEXT if "--text" in sys.argv else {})}.items():
        get(name, *source)
    if not os.path.exists(os.path.join(MODELS, "person.xml")):
        subprocess.run([sys.executable, os.path.join(HERE, "convert_person.py")], check=True)
    if "--describer" in sys.argv:
        snapshot_download("OpenVINO/Qwen3-VL-2B-Instruct-int8-ov", local_dir=os.path.join(MODELS, "qwen3-vl-2b-int8"))
    print("Done. The models are in", os.path.abspath(MODELS))
