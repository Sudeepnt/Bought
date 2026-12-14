"""Restore Listen audio for archived issues, one day at a time per queue."""
import subprocess
import sys

root='/srv/bought/pipeline/out'
for day in sys.argv[1:]:
    print('starting',day,flush=True)
    subprocess.run([sys.executable,root+'/rebuild_audio.py',day],check=True)
    subprocess.run([sys.executable,root+'/finalize-listen.py',day],check=True)
    print('restored',day,flush=True)
