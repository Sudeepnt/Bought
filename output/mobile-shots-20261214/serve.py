from pathlib import Path
from http.server import ThreadingHTTPServer
from functools import partial
import sys
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parents[1]))
from serve_local import RangeHandler
ThreadingHTTPServer(('127.0.0.1',8014),partial(RangeHandler,directory=str(P/'public'))).serve_forever()
