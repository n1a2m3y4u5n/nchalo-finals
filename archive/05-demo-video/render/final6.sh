# one-shot final: NAR=narration6v2 bash final6.sh   (rebuild comp+audio from narration json, farm render, encode, measure)
set -e; cd "$(dirname "$0")"
S="C:/Users/korea/AppData/Local/Temp/claude/23d779a2dd8545b7/2b40f887-cd17-4f22-bbeb-7f44a8bc9b85/scratchpad"; FF="/c/Users/korea/AppData/Roaming/Python/Python312/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
INTRO1=1 python mk6.py | tail -2
N=$(python -c "import re;h=open('comp6.html',encoding='utf8').read();print(int(round(float(re.search(r'const DUR=([0-9.]+)',h).group(1))*30)))")
rm -rf $S/fin6; END=$N bash farm.sh comp6.html $S/fin6 | tail -2
"$FF" -y -loglevel error -framerate 30 -i $S/fin6/f%05d.jpg -i ../v6-audio.wav -c:v libx264 -crf 16 -preset slow -vf "scale=in_range=pc:out_range=tv,format=yuv420p" -c:a aac -b:a 256k -shortest -movflags +faststart ../nchalo-demo-v6.mp4
"$FF" -hide_banner -i ../nchalo-demo-v6.mp4 -af ebur128=peak=true -f null - 2>&1 | grep -E "^\s+(I:|Peak:)"
