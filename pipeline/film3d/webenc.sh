#!/bin/bash
# web copies: smaller files load fast from R2. 16:9 at 1280 wide, 9:16 at 720 wide.
cd ~/Desktop/bought-3d
for d in out/*/; do id=$(basename $d); mkdir -p web/$id
  [ -f $d/16x9.mp4 ] && [ ! -f web/$id/16x9.mp4 ] && ffmpeg -v error -y -i $d/16x9.mp4 -vf scale=1280:-2 -c:v libx264 -preset slow -crf 28 -maxrate 3500k -bufsize 7000k -pix_fmt yuv420p -c:a aac -b:a 112k -movflags +faststart web/$id/16x9.mp4
  [ -f $d/9x16.mp4 ] && [ ! -f web/$id/9x16.mp4 ] && ffmpeg -v error -y -i $d/9x16.mp4 -vf scale=720:-2 -c:v libx264 -preset slow -crf 28 -maxrate 3000k -bufsize 6000k -pix_fmt yuv420p -c:a aac -b:a 112k -movflags +faststart web/$id/9x16.mp4
  for a in 16x9 9x16; do [ -f $d/$a.jpg ] && cp $d/$a.jpg web/$id/$a.jpg; done; cp $d/captions.vtt web/$id/ 2>/dev/null
done
