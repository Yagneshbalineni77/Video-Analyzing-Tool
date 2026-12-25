# V-JEPA 2 video-model features: one 2-second clip (16 frames) every 2 seconds, on the Intel graphics chip.
# usage: vjx.py feat models list.txt      (skips videos already done, so it can be restarted)
import sys, os, time, av, cv2, numpy as np, openvino as ov
out, M, lst = sys.argv[1:4]
k = ov.Core().compile_model(M + "/vjepa_l.xml", "GPU")      # f16 on the graphics chip: matched the original 0.9999 on a real clip
mu, sd = np.array([.485, .456, .406], np.float32), np.array([.229, .224, .225], np.float32)
vids = [v for v in open(lst, encoding="utf-8").read().splitlines() if v.strip()]
total = 0
for v in vids:
    c = av.open(v); s = c.streams.video[0]; total += float(s.duration * s.time_base) if s.duration else 0; c.close()
done_s, t_start = 0.0, time.time()
for v in vids:
    n = os.path.splitext(os.path.basename(v))[0]; f = os.path.join(out, n + ".vj.npz")
    c = av.open(v); st = c.streams.video[0]; st.codec_context.thread_type = "AUTO"; L = float(st.duration * st.time_base) if st.duration else 0
    if os.path.exists(f): done_s += L; c.close(); continue
    t0 = time.time(); nxt = 0.0; buf, T, Z = [], [], []
    for fr in c.decode(st):
        t = float(fr.pts * st.time_base)
        if t + 1e-3 < nxt: continue
        im = cv2.resize(fr.to_ndarray(format="rgb24"), (256, 256), interpolation=cv2.INTER_AREA)   # whole picture kept (portrait and landscape)
        buf.append(im); nxt += 1 / 8
        if len(buf) == 16:
            X = ((np.stack(buf).astype(np.float32) / 255 - mu) / sd).transpose(0, 3, 1, 2)[None]
            Z.append(k([np.ascontiguousarray(X)])[0][0]); T.append(t - 1.0); buf = []
    c.close()
    np.savez_compressed(f, t=np.array(T, np.float32), vj=np.array(Z, np.float32)); done_s += L
    el = time.time() - t_start; left = el / max(done_s, 1) * (total - done_s)
    print(f"{time.strftime('%H:%M')}  {n}: {len(T)} clips in {time.time() - t0:.0f}s   |  {done_s / total * 100:.0f}% done, about {left / 60:.0f} min left", flush=True)
print("VIDEO MODEL DONE", time.strftime("%H:%M"), flush=True)
