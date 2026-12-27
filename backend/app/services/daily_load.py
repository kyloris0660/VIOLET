"""Foreground backpressure. Only anonymous timings persist in process memory."""
from collections import OrderedDict, deque
from statistics import median
from threading import Lock
import time

_lock = Lock()
_until = 0
_groups = OrderedDict()
_level = 0
_last = 0


def importing():
    global _until
    with _lock:
        _until = time.monotonic()+8


def sample(signature, seconds):
    global _level, _last
    if not 0 < seconds < 120:
        return
    t=time.monotonic()
    with _lock:
        if signature not in _groups:
            if len(_groups)>=32:
                _groups.popitem(last=False)
            _groups[signature]=(deque(maxlen=7),deque(maxlen=3),[0])
        idle,active,streak=_groups[signature]
        _groups.move_to_end(signature)
        if t>=_until:
            idle.append(seconds)
            active.clear()
            streak[0]=0
            return
        if len(idle)<3:
            return
        active.append(seconds)
        if len(active)==3:
            base,loaded=median(idle),median(active)
            active.clear()
            slow=loaded>base*1.3 and loaded>base+.3
            streak[0]=streak[0]+1 if slow else 0
            if streak[0]>=2:
                _level=min(3,_level+1)
                _last=t
                streak[0]=0
            elif not slow and _level and t-_last>20:
                _level-=1
                _last=t


def profile(options):
    with _lock:
        level=_level
    return max(1,int(options.get("chunk",2))//(1+level)), min(3,float(options.get("delay",.18))*2**level)
