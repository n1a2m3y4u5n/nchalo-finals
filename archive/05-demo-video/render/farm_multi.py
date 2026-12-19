# FARM-ONLY: run P render.py processes (each with W Chromium workers) over [a,b) at BELOW_NORMAL priority.
# render.py does PNG decode/resize/accumulate in one Python thread, so >1 process per machine is ~2x faster.
import sys,os,subprocess
out,a,b,P,W=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5])
here=os.path.dirname(os.path.abspath(__file__)); n=b-a; P=max(1,min(P,n))
cuts=[a+round(n*i/P) for i in range(P+1)]
fl=0x00004000 if os.name=='nt' and os.environ.get('FARM_PRIO','below')=='below' else 0
ps=[subprocess.Popen([sys.executable,os.path.join(here,'render.py'),out,str(cuts[i]),str(cuts[i+1]),str(W)],cwd=here,creationflags=fl) for i in range(P) if cuts[i]<cuts[i+1]]
sys.exit(max(p.wait() for p in ps))
