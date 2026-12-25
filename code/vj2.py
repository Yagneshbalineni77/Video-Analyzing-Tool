import sys,time,torch,numpy as np,openvino as ov,cv2,av
from transformers import VJEPA2Model
M,V=sys.argv[1:3]
def clip(path,t0,n=16,fps=8):
    c=av.open(path); st=c.streams.video[0]; F=[]; want=[t0+i/fps for i in range(n)]; j=0
    for fr in c.decode(st):
        t=float(fr.pts*st.time_base)
        while j<n and t>=want[j]:
            im=fr.to_ndarray(format="rgb24"); h,w=im.shape[:2]; s=256/min(h,w); im=cv2.resize(im,(round(w*s),round(h*s)),interpolation=cv2.INTER_AREA); h,w=im.shape[:2]; y,x=(h-256)//2,(w-256)//2; F.append(im[y:y+256,x:x+256]); j+=1
        if j==n: break
    X=np.stack(F).astype(np.float32)/255; X=(X-[.485,.456,.406])/[.229,.224,.225]; return X.transpose(0,3,1,2)[None].astype(np.float32)
X=clip(V,60.0)
m=VJEPA2Model.from_pretrained("facebook/vjepa2-vitl-fpc64-256").eval()
with torch.no_grad(): z=m.get_vision_features(torch.from_numpy(X)).reshape(1,8,256,1024); ref=torch.cat([z.mean((1,2)),z[:,4:].mean((1,2))-z[:,:4].mean((1,2))],1).numpy()
c=ov.Core(); cc=lambda a,b=None:round(float(np.corrcoef(a.ravel(),(ref if b is None else b).ravel())[0,1]),4)
for d,cfg in(("GPU",{}),("GPU",{"INFERENCE_PRECISION_HINT":"f32"})):
    k=c.compile_model(M+"/vjepa_l.xml",d,cfg); r=k([X])[0]; t=time.time(); k([X]); k([X]); print(d,cfg or "f16","real clip match:",cc(r),"| mean part",cc(r[:,:1024],ref[:,:1024]),"| change part",cc(r[:,1024:],ref[:,1024:]) ,"| time",round((time.time()-t)/2,2),"s",flush=True)
