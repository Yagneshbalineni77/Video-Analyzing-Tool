"""Person detector (RT-DETR v2, Apache-2.0) -> models/person.xml, so it runs on the laptop's Intel graphics.

Only needed once. Output per picture: 300 rows of (person score, centre x, centre y, width, height), all 0 to 1.
Downloads the public weights the first time; no video or company data is sent anywhere.
"""
import os

import numpy as np
import openvino as ov
import torch
from transformers import RTDetrV2ForObjectDetection

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models", "person.xml")


class People(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.m = RTDetrV2ForObjectDetection.from_pretrained("PekingU/rtdetr_v2_r18vd").eval()

    def forward(self, x):
        o = self.m(pixel_values=x)
        return torch.cat([o.logits.sigmoid()[:, :, :1], o.pred_boxes], 2)      # class 0 = person


if __name__ == "__main__":
    net, x = People().eval(), torch.rand(1, 3, 640, 640)
    with torch.no_grad():
        want = net(x).numpy()
        m = ov.convert_model(torch.export.export(net, (x,), strict=False))       # this PyTorch no longer has torch.jit.trace
    m.reshape([1, 3, 640, 640])
    ov.save_model(m, OUT, compress_to_fp16=True)
    for device in ov.Core().available_devices:
        got = ov.Core().compile_model(OUT, device)([x.numpy()])[0]
        print(device, "biggest difference to the original:", float(np.abs(np.sort(got[0, :, 0])[-20:] - np.sort(want[0, :, 0])[-20:]).max()))
    print("saved", os.path.abspath(OUT))
