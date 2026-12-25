# Hide one job at a time, train on the rest, score the hidden one. Settings are tuned inside the training jobs only.
# usage: ev.py feat zips sbzip  "sig+aud"  "sig+zoom+dino+mot+aud" ...
import sys, os, re, glob, time, numpy as np, openpyxl, warnings; warnings.filterwarnings("ignore")
for k in("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS"): os.environ.setdefault(k,"1")
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
C=["VA","ENVA","NVA"]; DEEP=("sig","zoom","dino")
def grp(n): return re.sub(r"\s*\(.*?half.*?\)\s*$", "", n, flags=re.I)      # two halves of one job count as one
def load(F,*roots):
    V={}
    for x in sorted(sum([glob.glob(r+"/**/*.xlsx",recursive=True) for r in roots],[])):
        n=os.path.splitext(os.path.basename(x))[0]
        if not(os.path.exists(f"{F}/{n}.vis.npz") and os.path.exists(f"{F}/{n}.aud.npz")): print("not ready:",n); continue
        v=np.load(f"{F}/{n}.vis.npz"); a=np.load(f"{F}/{n}.aud.npz")["aud"]; N=min(len(v["t"]),len(a)); t=np.arange(N)*.5+.25; y=np.full(N,-1); ed=np.zeros(N,bool); txt=np.array([""]*N,object)
        for r in openpyxl.load_workbook(x,data_only=True)["Timeline"].iter_rows(min_row=2,values_only=True):
            k=(t>=r[3])&(t<r[4]); y[k]=C.index(r[6]); txt[k]=r[7]; ed|=(abs(t-r[3])<1)&(r[3]>0)
        k=y>=0; l2=lambda z:(z/np.linalg.norm(z,axis=1,keepdims=True)).astype(np.float32); d={u:l2(v[u][:N])[k] for u in DEEP}
        V[n]=dict(n=n,g=grp(n),proc=os.path.basename(os.path.dirname(x)).strip(),y=y[k],edge=ed[k],txt=txt[k],aud=a[:N][k],mot=np.log1p(np.abs(v["mot"][:N]))[k].astype(np.float32),**d)
    return V
def ctx(z,w):
    c=np.cumsum(np.vstack([np.zeros((1,z.shape[1])),z]),0); n=len(z); i=np.arange(n); a,b=np.clip(i-w,0,n),np.clip(i+w+1,0,n); return ((c[b]-c[a])/(b-a)[:,None]).astype(np.float32)
class Feat:
    def __init__(s,tr,use,dim):
        s.use=use; s.p=[]
        for u in use:
            X=np.vstack([s.c(u,v[u])[::2] for v in tr]); sc=StandardScaler().fit(X); s.p.append((sc,PCA(dim,whiten=True,random_state=0,svd_solver="randomized").fit(sc.transform(X)) if u in DEEP else None))
        s.f=StandardScaler().fit(np.vstack([s.raw(v)[::2] for v in tr]))
    def c(s,u,z): return z-z.mean(0) if u in DEEP or u=="aud" else z        # remove what is constant in this video (room, camera, background noise)
    def raw(s,v):
        O=[]
        for u,(sc,pc) in zip(s.use,s.p): h=sc.transform(s.c(u,v[u])); h=pc.transform(h) if pc else h; O+=[ctx(h,w) for w in(0,2,6)]
        return np.hstack(O)
    def __call__(s,v): return s.f.transform(s.raw(v))
def fit(tr,use,cs,dim=40,wt=None):
    f=Feat(tr,use,dim); X=np.vstack([f(v)[::2] for v in tr]); y=np.concatenate([v["y"][::2] for v in tr]); w=np.concatenate([np.full(len(v["y"][::2]),v.get("w",1.)) for v in tr])
    return f,{c:LogisticRegression(alpha=1/c,max_iter=150).fit(X,y,sample_weight=w) for c in cs}
def post(L,pen):                    # smoothed certainty for every half second (forward-backward)
    k=L.shape[1]; T=np.exp(-pen*(1-np.eye(k))); T/=T.sum(1,keepdims=True); P=np.exp(L-L.max(1,keepdims=True)); n=len(P); a=np.zeros((n,k)); b=np.ones((n,k)); a[0]=P[0]/P[0].sum()
    for i in range(1,n): q=(a[i-1]@T)*P[i]; a[i]=q/q.sum()
    for i in range(n-2,-1,-1): q=T@(b[i+1]*P[i+1]); b[i]=q/q.sum()
    g=a*b; return g/g.sum(1,keepdims=True)
CS,PEN=(1e-4,1e-3,1e-2),(0,1,2,3,4,6)
def lp(m,X): return np.log(m.predict_proba(X)+1e-6)
def one(V,g,use):
    tr=[v for v in V if v["g"]!=g]; te=[v for v in V if v["g"]==g]; gs=sorted({v["g"] for v in tr}); S={}
    for f in range(4):
        h=set(gs[f::4]); ff,M=fit([v for v in tr if v["g"] not in h],use,CS)
        for v in tr:
            if v["g"] in h:
                X=ff(v)
                for c,m in M.items():
                    L=lp(m,X)
                    for p in PEN: S.setdefault((c,p),[]).append((post(L,p).argmax(1)==v["y"]))
    c,p=max(S,key=lambda k:np.concatenate(S[k]).mean()); ff,M=fit(tr,use,[c]); return [(v["n"],post(lp(M[c],ff(v)),p),c,p) for v in te]
if __name__=="__main__":
    from joblib import Parallel,delayed; sys.stdout.reconfigure(encoding="utf-8")
    F=sys.argv[1]; D=load(F,*sys.argv[2:4]); V=list(D.values()); G=sorted({v["g"] for v in V}); print(len(V),"videos",len(G),"jobs",sum(len(v["y"]) for v in V)/120,"minutes")
    for spec in sys.argv[4:]:
        t0=time.time(); use=spec.split("+"); R=[r for q in Parallel(n_jobs=4)(delayed(one)(V,g,use) for g in G) for r in q]; rep(D,R,spec,F) if 0 else None
        P=np.concatenate([r[1] for r in R]); Y=np.concatenate([D[r[0]]["y"] for r in R]); E=np.concatenate([D[r[0]]["edge"] for r in R]); h=P.argmax(1); q=P.max(1); hi=q>=.6
        err=[abs((r[1].argmax(1)==0).mean()-(D[r[0]]["y"]==0).mean())*100 for r in R]
        print(f"\n### {spec}: 3-class {np.mean(h==Y)*100:.1f}% (always VA {np.mean(Y==0)*100:.1f}%) | away from boundaries {np.mean((h==Y)[~E])*100:.1f}% | VA-or-not {np.mean((h==0)==(Y==0))*100:.1f}% | VA% off by {np.mean(err):.1f} pts | sure {hi.mean()*100:.0f}% of time -> {np.mean((h==Y)[hi])*100:.1f}% right | {time.time()-t0:.0f}s",flush=True)
        for i in range(3): print(f"   {C[i]:4s} found {np.mean(h[Y==i]==i)*100:3.0f}%  correct when said {np.mean(Y[h==i]==i)*100 if (h==i).any() else 0:3.0f}%")
        import pickle; pickle.dump(R,open(f"{F}/R_{spec}.pkl","wb"))
        if spec==sys.argv[-1]:
            for n,p,c,pe in R: y=D[n]["y"]; k=p.argmax(1); print(f"   {D[n]['proc'][:18]:18s} {n[:42]:42s} {np.mean(k==y)*100:4.0f}%  VA {np.mean(k==0)*100:3.0f} vs {np.mean(y==0)*100:3.0f}  (C {c}, smooth {pe})")
