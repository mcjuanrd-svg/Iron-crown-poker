# Mide la cámara del vídeo original (zoom hacia atrás con vibración) fotograma a fotograma.
# Uso: python medir.py <vídeo original>  ->  fuentes/camara.json y trabajo/frames.npy (para placa.py)
import cv2, numpy as np, json, sys
from pathlib import Path
AQUI = Path(__file__).parent; FUENTES = AQUI / "fuentes"; TRABAJO = AQUI / "trabajo"
SALA = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala"
TRABAJO.mkdir(exist_ok=True)
cap = cv2.VideoCapture(sys.argv[1]); fr = []
while True:
    ok, f = cap.read()
    if not ok: break
    fr.append(f)
np.save(TRABAJO / "frames.npy", np.array(fr))
orb = cv2.ORB_create(4000)
g0 = cv2.cvtColor(fr[0], cv2.COLOR_BGR2GRAY); k0, d0 = orb.detectAndCompute(g0, None)
bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
out = []
for i, f in enumerate(fr):
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY); k, d = orb.detectAndCompute(g, None)
    m = bf.match(d0, d)
    a = np.float32([k0[x.queryIdx].pt for x in m]); b = np.float32([k[x.trainIdx].pt for x in m])
    M, inl = cv2.estimateAffinePartial2D(a, b, ransacReprojThreshold=2)
    s = float(np.hypot(M[0,0], M[1,0])); rot = float(np.degrees(np.arctan2(M[1,0], M[0,0])))
    out.append([round(s,4), round(rot,3), round(float(M[0,2]),2), round(float(M[1,2]),2), int(inl.sum())])
json.dump(out, open(FUENTES / "camara.json", "w"))
for i in range(0, len(out), 5): print(i, out[i])
