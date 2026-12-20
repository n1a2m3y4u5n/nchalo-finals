# Render farm (farm.sh)

Renders a comp on this PC + lab-main + lab-sub + lab-black in parallel. Output is the same as `render.py`:
`f%05d.jpg`, 1920x1080, in one folder on this PC.

```bash
cd /d/work/main-desk/dopamine-seoul-24/docs/finals/deck/video/render
bash farm.sh comp6.html <outdir>                      # final: DSF=2 SUB=4, frames 0..3400
DSF=1 SUB=1 bash farm.sh comp6.html <outdir>          # quick low-quality check
START=1200 END=1500 bash farm.sh comp6.html <outdir>  # re-render only a range into an existing outdir
```

- The comp html must sit in this render dir, because its relative paths (cf/, gen/, three/, anim2d/, ../../assets/) must resolve.
- Every run first syncs changed files to the labs: a size+mtime manifest diff, sent with tar over ssh. That covers new or replaced cf clip dirs, gen, three, anim2d, *.html, *.js and deck/assets. An unchanged package takes about 3 s. Render-output dirs (any dir holding fNNNNN.jpg), audio/video files and .env files are never shipped.
- Frames go into a work queue of `CHUNK` (30) frames. Each host runs several slots, and each slot is one `render.py` process with W Chromium workers that pulls the next free chunk. Slow 3D shots therefore balance out automatically. Lab frames are pulled back chunk by chunk while the rest still renders.
- At the end the script checks that every frame exists and opens as 1920x1080. Missing frames are re-rendered locally (up to `RETRIES`=2 passes). It prints `OK: N/N frames ... wall Ns`, or `FAILED` and exits 1.
- Logs go to `<outdir>/_farm_logs/`. `chunks.txt` has per-chunk timings and `render_<host>_<slot>.log` has the errors.

Env overrides: `DSF SUB START END CHUNK RETRIES NOSYNC=1 SYNCONLY=1`.
`HOSTS="local:6:3:4.3 lab-main:6:3:3.5 lab-sub:7:3:4.9 lab-black:6:3:2.7"` (host:slots:workers:fps-info) sets host:slots:workers per slot. Drop a host to skip it.

## Facts (measured 2026-12-19)
- Labs: `C:\nchalo-render\deck\...` (same relative layout), with their own venv `C:\nchalo-render\venv` (playwright 1.65.2 / chromium-1255, same build as this PC). Lab renders run at BELOW_NORMAL priority. lab-main also runs a `llama-server` (~18 GB RAM, ~50% CPU), which keeps priority.
- Fonts: the comp falls back to the system `Noto Sans KR` VF. Its MD5 is identical on all 4 PCs, and no PC has IBM Plex. Lab frames are **bit-identical** to local frames (pixel diff 0). A copy of the TTF is in `farmfont/` and `C:\nchalo-render\font`.
- lab-sub and lab-black are reached through lab-main (ssh ProxyJump over the lab LAN), because the direct Tailscale path is a slow DERP relay. Throughput: about 7 MB/s to lab-main and about 6 MB/s to the others.
- `render.py` is bound by one Python thread (PNG decode, resize, accumulate) at about 1.5 to 1.8 fps per process whatever W is. That is why each box runs several processes.
- farm.sh runs from a temp copy of itself, so you can edit it during a run without breaking that run. The last quarter of the range is split into small chunks (CHUNK/3) to shorten the tail.
- Throughput at DSF=2 SUB=4 on a 3D-heavy range, in seconds per frame per slot: local 1.5, lab-sub 1.9, lab-black 2.0, lab-main 4.6 (shares its CPU with llama-server). That totals about 12 fps, so 3400 frames take about 6 to 8 minutes of wall time. DSF=1 SUB=1 over all 3400 frames took 91 s.
