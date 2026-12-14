from pathlib import Path
import urllib.request,json,hashlib,concurrent.futures,shutil
r=Path(__file__).parent
items=[('google-documentation-style.md','https://raw.githubusercontent.com/google/styleguide/gh-pages/docguide/style.md'),('3blue1brown-video-workflow.md','https://raw.githubusercontent.com/3b1b/videos/master/README.md'),('gltf-sample-assets-workflow.md','https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/README.md'),('buggy-model-provenance.md','https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/Buggy/README.md')]
def get(x):
 name,url=x
 try:
  data=urllib.request.urlopen(url,timeout=25).read();(r/name).write_bytes(data);return dict(file=name,url=url,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),kind='downloaded original Markdown')
 except Exception as e:return dict(file=name,url=url,error=str(e))
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:d=list(ex.map(get,items))
shutil.copy('/Users/sudeepnt/.codex/attachments/01400d90-3bf3-44e9-afd8-5ce3d43ab735/goal-objective.md',r/'owner-supplied-storytelling.md')
(r/'inventory.json').write_text(json.dumps(d,indent=2));print(json.dumps(d,indent=2))
