"""Read the selected interpreter's metadata without importing the application."""
import contextlib
import importlib
import importlib.metadata as metadata
import io
import json
import os
from pathlib import Path
import sys
import sysconfig

packages={}
for item in metadata.distributions():
    name=item.metadata.get('Name')
    if name:packages[name]={'version':item.version,'requires':item.requires or []}
result={'python':sys.executable,'prefix':sys.prefix,'base_prefix':sys.base_prefix,
        'version':list(sys.version_info[:3]),'packages':packages,
        'externally_managed':sys.prefix==sys.base_prefix and (Path(sysconfig.get_path('stdlib'))/'EXTERNALLY-MANAGED').exists(),
        'writable':os.access(sysconfig.get_path('purelib'),os.W_OK),'imports':{}}
if len(sys.argv)>1:
    for module in json.loads(sys.argv[1]):
        print('Checking import: '+module,file=sys.stderr,flush=True)
        try:
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                importlib.import_module(module)
            result['imports'][module]='ok'
        except Exception as exc:result['imports'][module]=type(exc).__name__+': '+str(exc)
print(json.dumps(result))
