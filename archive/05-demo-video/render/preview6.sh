S="C:/Users/korea/AppData/Local/Temp/claude/23d779a2dd8545b7/2b40f887-cd17-4f22-bbeb-7f44a8bc9b85/scratchpad"; FF="/c/Users/korea/AppData/Roaming/Python/Python312/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
rm -rf $S/pv6; mkdir -p $S/pv6; COMP=comp6.html DSF=1 SUB=1 python render.py $S/pv6 0 3400 10 > $S/pv6.log 2>&1; ls $S/pv6 | wc -l
"$FF" -y -loglevel error -framerate 30 -i $S/pv6/f%05d.jpg -i ../v6-audio.wav -c:v libx264 -crf 23 -preset veryfast -vf "scale=in_range=pc:out_range=tv,format=yuv420p" -c:a aac -b:a 192k -shortest -movflags +faststart ../v6-preview.mp4
rm -rf $S/qa7; python qa6.py $S/pv6 $S/qa7 $(python -c "import json;print(','.join('%.3f'%(b*2.2222) for b in [2,5,9,17,25,28,36,42,45,48]))") | tail -1
python -c "
from PIL import Image;import glob
fs=sorted(glob.glob(r'$S/qa7/seam_*.jpg'));ims=[Image.open(f) for f in fs];w=2400
ims=[i.resize((w,int(i.height*w/i.width))) for i in ims];H=sum(i.height for i in ims);o=Image.new('RGB',(w,H),'white');y=0
for i in ims:o.paste(i,(0,y));y+=i.height
o.save(r'$S/qa7/seams_all.jpg',quality=85)"
date +%H:%M
