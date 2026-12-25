# picture features at 2 per second: whole picture + zoom on the moving hands. usage: vis2.py out models listfile
import sys, os, time, av, cv2, numpy as np, openvino as ov
out,M,lst=sys.argv[1:4]; core=ov.Core(); dev="GPU" if "GPU" in core.available_devices else "CPU"; N=8
def net(f,o):
    m=core.read_model(f"{M}/{f}.onnx"); m.reshape({m.inputs[0]:[N,3,224,224]}); k=core.compile_model(m,dev); return lambda X:k([X])[k.output(o)].copy()
S,D=net("sig_vision","pooler_output"),net("dino","last_hidden_state")
mu,sd=np.array([.485,.456,.406],np.float32),np.array([.229,.224,.225],np.float32)
def batch(f,A,norm):
    R=[]
    for i in range(0,len(A),N):
        X=np.stack(A[i:i+N]).astype(np.float32)/255; n=len(X); X=norm(X)
        if n<N: X=np.concatenate([X,np.repeat(X[-1:],N-n,0)])
        R.append(f(np.ascontiguousarray(X.transpose(0,3,1,2)))[:n])
    return np.concatenate(R)
sz=lambda b:cv2.resize(b,(224,224),interpolation=cv2.INTER_AREA)
for v in open(lst,encoding="utf-8").read().splitlines():
    n=os.path.splitext(os.path.basename(v))[0]; f=os.path.join(out,n+".vis.npz")
    if os.path.exists(f): continue
    t0=time.time(); c=av.open(v); st=c.streams.video[0]; st.codec_context.thread_type="AUTO"; nxt=0.0; W,Z,T,mo=[],[],[],[]; pg=None; heat=np.zeros((32,32),np.float32); acc=[]; s,z,d=[],[],[]
    def flush():
        if W: s.append(batch(S,W,lambda X:(X-.5)/.5)); z.append(batch(S,Z,lambda X:(X-.5)/.5)); q=batch(D,W,lambda X:(X-mu)/sd); d.append(np.concatenate([q[:,0],q[:,1:].mean(1)],1)); W.clear(); Z.clear()
    for fr in c.decode(st):
        t=float(fr.pts*st.time_base)
        if t+1e-3<nxt-.14: continue
        im=fr.to_ndarray(format="rgb24"); g=cv2.resize(cv2.cvtColor(im,cv2.COLOR_RGB2GRAY),(64,64),interpolation=cv2.INTER_AREA).astype(np.float32)
        if pg is not None:
            (dx,dy),_=cv2.phaseCorrelate(pg,g); q=np.abs(g-cv2.warpAffine(pg,np.float32([[1,0,dx],[0,1,dy]]),(64,64),borderMode=cv2.BORDER_REPLICATE))
            acc.append(np.r_[q.reshape(4,16,4,16).mean((1,3)).ravel(),q.mean(),abs(dx),abs(dy)]); h=cv2.resize(q,(32,32),interpolation=cv2.INTER_AREA)
            if abs(dx)+abs(dy)<3: heat=.7*heat+.3*h
        pg=g
        if t+1e-3>=nxt:
            b=cv2.boxFilter(heat,-1,(16,16),borderType=cv2.BORDER_CONSTANT)[8:25,8:25]; y,x=np.unravel_index(b.argmax(),b.shape); H,L=im.shape[:2]; y0,x0=int(y/32*H),int(x/32*L)
            W.append(sz(im)); Z.append(sz(im[y0:y0+H//2,x0:x0+L//2])); mo.append(np.r_[np.mean(acc,0) if acc else np.zeros(19),y/16,x/16]); acc=[]; T.append(t); nxt+=.5; pg=None
            if len(W)==64: flush()
    flush(); np.savez_compressed(f,t=np.array(T),sig=np.concatenate(s),zoom=np.concatenate(z),dino=np.concatenate(d),mot=np.array(mo,np.float32)); print(f"{n}: {len(T)} pictures in {time.time()-t0:.0f}s",flush=True)
