import cv2, numpy as np, sys, json
A='../../assets/'
im=cv2.imread(A+'tech-course-map.png')
y0,y1=230,1220
c=im[y0:y1].copy()
b,g,r=[c[:,:,i].astype(int) for i in range(3)]
m=((b>200)&(r<90)&(g<130)&(g>50)).astype(np.uint8)
blob=cv2.morphologyEx(m,cv2.MORPH_OPEN,np.ones((23,23),np.uint8))
blob=cv2.morphologyEx(blob,cv2.MORPH_CLOSE,np.ones((41,41),np.uint8))
blob=cv2.dilate(blob,np.ones((11,11),np.uint8))
route=(m&(1-blob)).astype(np.uint8)
k=1170/702
P=[(405,282),(440,270),(445,245),(470,225),(520,237),(470,212),(400,190),(350,192),(300,228),(255,330),(240,365),(180,400),(175,425),(160,445),(215,452),(240,465)]
P=np.array(P,float)*k
segs=list(zip(P[:-1],P[1:])); L=[0]
for a,bb in segs: L.append(L[-1]+np.linalg.norm(bb-a))
tot=L[-1]
ys,xs=np.nonzero(route); pts=np.stack([xs,ys],1).astype(float)
best=np.full(len(pts),1e9); par=np.zeros(len(pts))
for i,(a,bb) in enumerate(segs):
    d=bb-a; t=np.clip(((pts-a)@d)/(d@d),0,1); proj=a+t[:,None]*d
    dd=np.linalg.norm(pts-proj,axis=1); u=dd<best
    best[u]=dd[u]; par[u]=(L[i]+t*np.linalg.norm(d))[u]
ok=best<24
rm=np.zeros(route.shape,np.uint8); pm=np.zeros(route.shape,float)
rm[ys[ok],xs[ok]]=1; pm[ys[ok],xs[ok]]=par[ok]/tot
rd=cv2.dilate(rm,np.ones((5,5),np.uint8))
pmd=cv2.dilate(pm,np.ones((5,5),np.uint8))  # max param nearby
erased=cv2.inpaint(c,rd*255,7,cv2.INPAINT_TELEA)
bb=cv2.dilate(blob,np.ones((7,7),np.uint8))>0
erased[bb]=c[bb]; rd[bb]=0
full=im.copy(); full[y0:y1]=erased
cv2.imwrite('gen/course-map-erased.png',full)
N=45
for kk in range(N+1):
    a=((rd>0)&(pmd<=kk/N+1e-9)).astype(np.uint8)*255
    o=np.dstack([c,a]); cv2.imwrite(f'gen/route_{kk:03d}.png',o)
vis=erased.copy(); a=(rd>0)&(pmd<=0.5); vis[a]=c[a]
cv2.imwrite(sys.argv[1],cv2.resize(vis,(702,594)))
# pin positions in full-res coords for JS
json.dump({'y0':y0,'P':(P+[0,y0]).tolist(),'L':[l/tot for l in L]},open('gen/route.json','w'))
