# sound features on the same 0.5 s grid. usage: aud2.py outdir video...
import sys, os, time, av, numpy as np
from scipy.signal import stft
out, vids = sys.argv[1], sys.argv[2:]; SR=16000
def mel(n,nf):
    h=lambda f:2595*np.log10(1+f/700); p=700*(10**(np.linspace(h(60),h(7800),n+2)/2595)-1); fr=np.linspace(0,SR/2,nf)
    return np.stack([np.clip(np.minimum((fr-p[i])/(p[i+1]-p[i]),(p[i+2]-fr)/(p[i+2]-p[i+1])),0,None) for i in range(n)])
for v in vids:
    n=os.path.splitext(os.path.basename(v))[0]; c=av.open(v)
    if not c.streams.audio: print(n,"no sound"); continue
    t0=time.time(); r=av.AudioResampler(format="s16",layout="mono",rate=SR); x=[]
    for fr in c.decode(c.streams.audio[0]):
        for q in r.resample(fr): x.append(q.to_ndarray().ravel())
    x=np.concatenate(x).astype(np.float32)/32768
    _,_,Z=stft(x,SR,nperseg=512,noverlap=352); P=np.abs(Z)**2; L=np.log(mel(40,P.shape[0])@P+1e-9)   # 100 frames/s
    L=L-np.median(L,1,keepdims=True); on=np.clip(np.diff(L,axis=1,prepend=L[:,:1]),0,None); k=50; N=L.shape[1]//k
    f=[]
    for i in range(N):
        a,b=L[:,i*k:(i+1)*k],on[:,i*k:(i+1)*k]; e=b.mean(0); f.append(np.r_[a.mean(1),a.max(1),b.max(1),e.max(),e.std(),(e>1.0).sum(),(e>2.0).sum()])
    np.savez_compressed(os.path.join(out,n+".aud.npz"),aud=np.array(f,np.float32)); print(f"{n}: {N} steps in {time.time()-t0:.0f}s",flush=True)
