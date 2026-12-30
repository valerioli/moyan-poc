"""Runs the browser scenario on an isolated loopback server with no cloud calls."""
import os,sys,subprocess,tempfile,time,urllib.request
from pathlib import Path
root=Path(__file__).resolve().parents[1]
port='18798' if '--transfer' in sys.argv else '18797'
with tempfile.TemporaryDirectory() as d:
    env=dict(os.environ, MOYAN_LITERATURE="0", MOYAN_AI="0", MOYAN_PRIVATE_DIR=str(Path(d)/'private'))
    p=subprocess.Popen([sys.executable,'-B','start.py','--port',port,'--no-browser'],cwd=root,env=env)
    try:
        for _ in range(65):
            if p.poll() is not None: raise RuntimeError('Server did not start')
            try:
                with urllib.request.urlopen('http://127.0.0.1:'+port,timeout=1) as r:
                    if r.status==200:break
            except OSError:time.sleep(.2)
        else:raise RuntimeError("Server timeout")
        raise SystemExit(subprocess.run(['node','tests/transfer.cjs' if '--transfer' in sys.argv else 'tests/desk.cjs' if '--desk' in sys.argv else 'tests/flow.cjs'],cwd=root,env=env).returncode)
    finally:
        p.terminate();p.wait(8)
