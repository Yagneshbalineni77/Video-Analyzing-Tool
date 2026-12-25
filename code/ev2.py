# quick comparisons with fixed settings (the ones the full test chose almost every time: C 0.0001, smoothing 2)
import sys, os, time, numpy as np
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from ev import *
from joblib import Parallel,delayed
sys.stdout.reconfigure(encoding="utf-8")
def cut(v,a,b,**k): return {**{q:(z[a:b] if isinstance(z,np.ndarray) and len(z)==len(v["y"]) else z) for q,z in v.items()},**k}
def job(V,g,use,c,pen,same,teach,bal):
    te=[v for v in V if v["g"]==g]; tr=[v for v in V if v["g"]!=g and (not same or kind(v)==kind(te[0]))]; out=[]
    for v in te:
        m=int(len(v["y"])*.3); T=tr+([cut(v,0,m,w=float(teach))] if teach else [])
        f,M=fit(T,use,[c]); L=lp(M[c],f(v))
        if bal:                          # do not favour VA only because it is common
            y=np.concatenate([q["y"] for q in tr]); L=L-bal*np.log(np.bincount(y,minlength=3)/len(y))
        out.append((v["n"],post(L,pen),v["y"],m))
    return out
kind=lambda v:"cladding" if "cladd" in v["proc"].lower() else v["proc"]
if __name__=="__main__":
    F=sys.argv[1]; V=list(load(F,*sys.argv[2:4]).values()); G=sorted({v["g"] for v in V}); A="sig+zoom+dino+mot+aud"
    for name,use,c,p,same,teach,bal in [("everything",A,1e-4,2,0,0,0),("everything, softer",A,1e-5,2,0,0,0),("sound only","aud",1e-4,2,0,0,0),("pictures only","sig+zoom+dino+mot",1e-4,2,0,0,0),("no zoom","sig+dino+mot+aud",1e-4,2,0,0,0),
            ("everything, balanced half",A,1e-4,2,0,0,.5),("trained on same process only",A,1e-4,2,1,0,0),("taught first 30% of this video",A,1e-4,2,0,3,0)]:
        t=time.time(); R=[r for q in Parallel(n_jobs=4)(delayed(job)(V,g,use.split("+"),c,p,same,teach,bal) for g in G) for r in q]
        def sc(sel):
            h=np.concatenate([r[1].argmax(1)[sel(r)] for r in R]); y=np.concatenate([r[2][sel(r)] for r in R]); return f"{np.mean(h==y)*100:.1f}% found "+"/".join(f"{np.mean(h[y==i]==i)*100:.0f}" for i in range(3))
        va=np.mean([abs((r[1].argmax(1)==0).mean()-(r[2]==0).mean())*100 for r in R])
        print(f"{name:34s} all: {sc(lambda r:slice(None))} | last 70% only: {sc(lambda r:slice(r[3],None))} | VA% off {va:.0f} | cladding videos {np.mean(np.concatenate([(r[1].argmax(1)==r[2]) for r in R if 'ladding' in r[0]]))*100:.1f}%  ({time.time()-t:.0f}s)",flush=True)
