import sys,time,json,torch,numpy as np,openvino as ov,huggingface_hub as h
from transformers import VJEPA2Model
M=sys.argv[1]; rid="facebook/vjepa2-vitl-fpc64-256"

m=VJEPA2Model.from_pretrained(rid,torch_dtype=torch.float32).eval()
class Enc(torch.nn.Module):
    def __init__(s,m): super().__init__(); s.m=m
    def forward(s,x):
        z=s.m.get_vision_features(x)                       # (1, 8*16*16, 1024)
        z=z.reshape(1,8,256,1024); a=z.mean((1,2)); d=z[:,4:].mean((1,2))-z[:,:4].mean((1,2)); return torch.cat([a,d],1)
e=Enc(m); x=torch.zeros(1,16,3,256,256)
with torch.no_grad(): y=e(x); np.save(M+"/vj_ref.npy",y.numpy())
ep=torch.export.export(e,(x,)); ir=ov.convert_model(ep); ov.save_model(ir,M+"/vjepa_l.xml",compress_to_fp16=True); c=ov.Core()
for d in("GPU","CPU"):
    k=c.compile_model(M+"/vjepa_l.xml",d); X=np.random.rand(1,16,3,256,256).astype(np.float32); X0=np.zeros((1,16,3,256,256),np.float32); r=k([X0])[0]; print(d,"matches PyTorch:",round(float(np.corrcoef(r.ravel(),np.load(M+"/vj_ref.npy").ravel())[0,1]),4)); t=time.time(); [k([X]) for _ in range(3)]; print(d,"one clip",round((time.time()-t)/3,2),"s",flush=True)
