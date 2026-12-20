"""Share immutable CT/CC inputs across relocation parameter experiments."""
from pathlib import Path
import copy
import hashlib
import json
import shutil
from pyquakeloc.contracts import atomic_json,digest_file,waveform_files


def folders(config,kind):
    root=Path(config['project']['output_dir'])/'05_relocate'
    return sorted((p for p in root.glob(kind+'[0-9]*') if p.is_dir() and p.name[len(kind):].isdigit()),key=lambda p:int(p.name[len(kind):]),reverse=True)


def read(config,kind,name):
    import re
    if not re.fullmatch(kind+r'[0-9]{2,6}',name):raise ValueError(f'Choose {kind}01, {kind}02, ... or auto.')
    folder=Path(config['project']['output_dir'])/'05_relocate'/name
    path=folder/'version.json'
    if not path.is_file():raise ValueError(f'No saved differential input: {name}')
    record=json.loads(path.read_text())
    for filename,digest in record['outputs'].items():
        if not (folder/filename).is_file() or digest_file(folder/filename)!=digest:
            raise ValueError(f'{name}/{filename} changed; this input version cannot be reused.')
    return folder,record


def configure(config):
    """An explicit input selector uses that input's recorded physical settings."""
    versions=config.get('versions',{}).get('inputs',{})
    ct,cc=versions.get('ct','auto'),versions.get('cc','auto')
    if cc not in ('auto','latest'):
        if not config['relocate']['cross_correlation']['enabled']:
            raise ValueError('Enable cross-correlation before selecting a saved CC input, or set CC input to auto.')
        _,record=read(config,'cc',cc)
        config['relocate']['cross_correlation']=copy.deepcopy(record['settings'])
        if ct in ('auto','latest'):ct=record['ct_version']
    if ct not in ('auto','latest'):
        _,record=read(config,'ct',ct)
        config['relocate']['hypodd']['ph2dt']=record['settings']
    config['_experiment']['ct_selection']=ct;config['_experiment']['cc_selection']=cc


def signature(config,kind,work):
    work=Path(work);root=Path(config['project']['root'])
    if kind=='ct':
        paths=[work/'phase_legacy.dat',work/'station.dat',work/'ph2dt.inp']
        settings=config['relocate']['hypodd']['ph2dt']
        code=[root/'ph2dt_runner.py',*sorted((root/'engines/5_relocate').rglob('*.py'))]
    else:
        paths=[work/'phase.dat',work/'dte.ct']
        paths+=list(waveform_files(config,directory=config['relocate']['waveform_dir']))
        magnitude=config.get('_experiment',{}).get('magnitude_input')
        if magnitude and config['relocate']['cross_correlation'].get('magnitude_file')=='auto':paths.append(Path(magnitude))
        custom=config['relocate']['cross_correlation'].get('magnitude_file')
        if custom and custom!='auto':paths.append(Path(custom))
        settings=config['relocate']['cross_correlation']
        code=[root/'cc_runner.py',root/'engines/5_relocate/dd/cc.py']
    # Local generated filenames are stable across rel01/rel02; external source
    # identities and bytes remain part of the fingerprint.
    files={str(p.relative_to(work)) if p.is_relative_to(work) else str(p):digest_file(p) for p in paths}
    source={str(p.relative_to(root)):digest_file(p) for p in code if p.is_file() and '__pycache__' not in p.parts}
    value={'settings':settings,'files':files,'source':source,'python':config['runtime']['python']}
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


DIFFERENTIAL_FILES = {'ct': ('dte.ct','event.dat','event.sel'), 'cc': ('dte.cc',)}


def restore(config,kind,work):
    experiment = config['_experiment']
    if kind in experiment.get('sources', {}):
        folder = Path(config[kind]['work_dir'])
        for filename in DIFFERENTIAL_FILES[kind]:
            shutil.copyfile(folder / filename, Path(work) / filename)
        experiment[kind+'_version'] = experiment['sources'][kind]
        print(f'{kind.upper()} input | reused {folder.name}',flush=True)
        return True
    fingerprint=signature(config,kind,Path(work))
    choice=config.get('_experiment',{}).get(kind+'_selection','auto')
    candidates=[read(config,kind,choice)] if choice not in ('auto','latest') else []
    if not candidates:
        for folder in folders(config,kind):
            try:candidates.append(read(config,kind,folder.name))
            except (ValueError,OSError,KeyError):continue
    for folder,record in candidates:
        if record.get('signature')!=fingerprint:
            if choice not in ('auto','latest'):raise ValueError(f'{choice} does not match the selected catalog, stations, waveform inputs or differential parameters. Select auto to create compatible inputs.')
            continue
        for filename in record['outputs']:shutil.copyfile(folder/filename,Path(work)/filename)
        config['_experiment'][kind+'_version']=folder.name
        print(f'{kind.upper()} input | reused {folder.name}',flush=True)
        return True
    return False


def store(config,kind,work):
    work=Path(work);folder=Path(config['project']['output_dir'])/'05_relocate';folder.mkdir(parents=True,exist_ok=True)
    n=1
    while (folder/f'{kind}{n:02d}').exists():n+=1
    target=folder/f'{kind}{n:02d}';target.mkdir()
    names=DIFFERENTIAL_FILES[kind]
    for name in names:shutil.copyfile(work/name,target/name)
    record={'signature':signature(config,kind,work),'outputs':{name:digest_file(target/name) for name in names},
            'settings':config['relocate']['hypodd']['ph2dt'] if kind=='ct' else config['relocate']['cross_correlation'],
            'absolute_version':config['_experiment']['sources'].get('absolute'),
            'relocation_version':config['_experiment']['version']}
    if kind=='cc':record['ct_version']=config['_experiment']['ct_version']
    atomic_json(target/'version.json',record)
    (target/'parameters.yaml').write_text(__import__('yaml').safe_dump(record['settings'],sort_keys=False))
    config['_experiment'][kind+'_version']=target.name
    print(f'{kind.upper()} input | saved {target.name}',flush=True)
    return target.name
