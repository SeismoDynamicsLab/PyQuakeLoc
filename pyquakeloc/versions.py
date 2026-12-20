"""Stage versions and explicit input selection."""
from __future__ import annotations
from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
from tempfile import mkdtemp
import yaml
from pyquakeloc.contracts import atomic_json, digest_file

STAGES=('download','pick','associate','absolute','magnitude','absolute_uncertainty','ct','cc','relocate','bootstrap')
FOLDERS={'download':'00_download','pick':'01_pick','associate':'02_associate','absolute':'03_absolute',
         'magnitude':'04_magnitude','absolute_uncertainty':'03_absolute_quality','ct':'05_ct','cc':'05_cc',
         'relocate':'05_relocate','bootstrap':'06_bootstrap'}


DEFAULT_VERSION='v1'


def defaults():
    return dict(enabled=True,inputs=dict.fromkeys(STAGES,DEFAULT_VERSION),outputs={s:DEFAULT_VERSION for s in STAGES},notes={s:'' for s in STAGES})


def safe_name(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,47}',value):
        raise ValueError('Version names need 1-48 letters, numbers, underscores, dots or hyphens; start with a letter or number.')
    return value


def root(config):return Path(config['project']['output_dir'])


def receipt(config,stage,name):
    safe_name(name)
    return root(config)/'manifests'/(stage+'.json' if name=='base' else stage+'__'+name+'.json')


def entries(config,stage,complete_only=True):
    paths=list((root(config)/'manifests').glob(stage+'__*.json'))
    base=receipt(config,stage,'base')
    if base.exists():paths.append(base)
    result=[]
    for path in paths:
        try:
            value=json.loads(path.read_text())
            if complete_only and value.get('status')!='complete':continue
            name='base' if path.name==stage+'.json' else path.stem[len(stage)+2:]
            safe_name(name)
            result.append(dict(name=name,status=value.get('status','unknown'),
                time=value.get('completed_at',''),path=str(path),record=value))
        except (ValueError,OSError,KeyError):continue
    return sorted(result,key=lambda r:(r['time'],Path(r['path']).stat().st_mtime_ns,r['name']))


def available(config,stage):return [r['name'] for r in entries(config,stage)]


def load(config,stage,name):
    path=receipt(config,stage,name)
    if not path.is_file():raise ValueError(f'No {stage} version {name}. List versions or run that stage first.')
    value=json.loads(path.read_text())
    if value.get('status')!='complete':raise ValueError(f'{stage} / {name} is {value.get("status","unknown")}, not complete.')
    saved=value.get('resolved_config')
    if not saved and name=='base':
        saved=migrate_legacy(config,write=False).get(stage,{}).get('resolved_config')
    if not saved:raise ValueError(f'{stage} / {name} has no saved stage configuration. Its legacy receipt must be migrated first.')
    return saved


def select(config,stage,providers):
    choice=config.get('versions',{}).get('inputs',{}).get(stage,DEFAULT_VERSION)
    if stage in ('ct','cc') and choice in ('auto','latest'):
        choice=DEFAULT_VERSION
    planned=providers.get(stage)
    if planned is not None and (choice in ('auto','latest') or version_of(planned)==choice):
        return planned
    if choice in ('auto','latest'):
        rows=entries(config,stage)
        if not rows:raise ValueError(f'No completed {stage} input version. Run {stage} first, or select an existing version.')
        preferred=next((row for row in rows if row['name']==DEFAULT_VERSION),None) if choice=='auto' else None
        choice=(preferred or rows[-1])['name']
    safe_name(choice)
    return load(config,stage,choice)


def version_of(config,stage=None):
    exp=config.get('_experiment',{})
    if stage is None or stage==exp.get('stage'):return exp.get('version','base')
    return exp.get('lineage',{}).get(stage,'base')


def directory(config,stage,name):
    safe_name(name)
    return root(config)/FOLDERS[stage]/name


def named_differentials(config):
    return 'ct' in config.get('versions', {}).get('outputs', {})


def enabled(config, stage):
    if stage == 'ct':
        return named_differentials(config) and config['relocate']['enabled']
    if stage == 'cc':
        return enabled(config, 'ct') and config['relocate']['cross_correlation']['enabled']
    return config[stage]['enabled']


def parents(config,stage):
    a='absolute' if config['absolute']['enabled'] else 'associate'
    magnitude=['magnitude'] if config['magnitude']['enabled'] else []
    quality=['absolute_uncertainty'] if config['absolute_uncertainty']['enabled'] else []
    differentials=(['ct'] + (['cc'] if enabled(config, 'cc') else [])) if enabled(config, 'ct') else []
    mapping={'download':[], 'pick':['download'] if config['download']['enabled'] else [],
             'associate':['pick'] if config['pick']['enabled'] else [],
             'absolute':['associate'],'magnitude':[a],'absolute_uncertainty':['absolute'],
             'ct':[a], 'cc':['ct']+magnitude,
             'relocate':[a]+magnitude+quality+differentials,
             'bootstrap':['relocate']}
    return mapping[stage]


def context(base,stage,name,chosen):
    cfg=copy.deepcopy(base);lineage={};sources={}
    for parent,producer in chosen.items():
        parent_lineage=dict(producer.get('_experiment',{}).get('lineage',{}))
        parent_lineage[parent]=version_of(producer)
        for ancestor,version in parent_lineage.items():
            if ancestor in lineage and lineage[ancestor]!=version:
                raise ValueError(f'Incompatible input versions: {parent} uses {ancestor}/{version}, but another selected input uses {ancestor}/{lineage[ancestor]}. Choose inputs from the same lineage.')
            lineage[ancestor]=version
            cfg[ancestor]=copy.deepcopy(producer[ancestor])
        sources[parent]=version_of(producer)
    # External waveform inputs are frozen too, even when download/pick were
    # supplied from outside the version graph.
    if chosen:cfg['download']=copy.deepcopy(next(iter(chosen.values()))['download'])
    # Downstream stages inherit the actual data interval and waveform source.
    if chosen and stage not in ('associate','pick','download'):
        first=next(iter(chosen.values()))
        for key in ('start_time','end_time'):cfg['region'][key]=first['region'][key]
    extra={}
    folder=directory(cfg,stage,name)
    if stage in ('ct','cc'):
        relocation=cfg['relocate']
        settings=({'ph2dt':relocation['hypodd']['ph2dt'],
                   'allocation_gb':relocation.get('maximum_pairing_allocation_gb',8.0)}
                  if stage=='ct' else relocation['cross_correlation'])
        cfg[stage]={'enabled':True,'work_dir':str(folder),'settings':copy.deepcopy(settings)}
    s=cfg[stage]
    if stage in ('download','pick','associate','bootstrap'):s['output_dir']=str(folder)
    if stage=='pick':
        if 'download' in chosen:s['input_dir']=cfg['download']['output_dir']
    if stage=='associate':
        if 'pick' in chosen:
            s['picks_dir']=cfg['pick']['output_dir']
            cfg['download']['output_dir']=chosen['pick']['download']['output_dir']
    if stage=='absolute':
        s.update(catalog_file=str(Path(cfg['associate']['output_dir'])/'catalog_merged.csv'),
                 assignments_file=str(Path(cfg['associate']['output_dir'])/'assignments_merged.csv'),
                 stations_dir=cfg['associate']['output_dir'],output_file=str(folder/'catalog_absolute.csv'))
    if stage=='magnitude':
        source=Path(s['response_file'])
        extra.update(response_source=str(source),response_source_sha256=digest_file(source) if source.is_file() else None,
                     response_provider=cfg['download']['provider'] if s.get('response_download',{}).get('provider','auto')=='auto' else s['response_download']['provider'])
        s['response_file']=str(folder/'stations.xml')
        s.update(output_file=str(folder/Path(s['output_file']).name),phase_file=str(folder/'phase.dat'),
                 station_file=str(folder/'station.dat'),waveform_dir=cfg['download']['output_dir'],
                 absolute_catalog_file=cfg['absolute']['output_file'] if cfg['absolute']['enabled'] else str(Path(cfg['associate']['output_dir'])/'catalog_merged.csv'))
    if stage=='absolute_uncertainty':
        s.update(input_file=cfg['absolute']['output_file'],output_catalog_file=str(folder/'catalog_absolute_quality.csv'),
                 summary_file=str(folder/'absolute_uncertainty_summary.json'),metrics_file=str(folder/'absolute_uncertainty_metrics.csv'))
    # Paths consumed by the format adapters follow the selected association.
    if stage in ('magnitude','ct','cc','relocate'):
        cfg['absolute']['stations_dir']=cfg['associate']['output_dir']
        cfg['relocate']['assignments_input']=str(Path(cfg['associate']['output_dir'])/'assignments_merged.csv')
        cfg['relocate']['catalog_input']=str(Path(cfg['associate']['output_dir'])/'catalog_merged.csv')
    if stage in ('ct','cc','relocate'):
        cfg['relocate'].update(work_dir=str(folder),phase_file=str(folder/'phase.dat'),
                               station_file=str(folder/'station.dat'),waveform_dir=cfg['download']['output_dir'])
    if stage=='relocate':
        if 'ct' in chosen:
            s['hypodd']['ph2dt']=cfg['ct']['settings']['ph2dt']
            extra['ct_selection']=sources['ct']
        if 'cc' in chosen:
            s['cross_correlation']=copy.deepcopy(cfg['cc']['settings'])
            extra['cc_selection']=sources['cc']
        if cfg['magnitude']['enabled']:extra['magnitude_input']=cfg['magnitude']['output_file']
        # Each relocation owns its enriched catalog; the upstream magnitude
        # version remains immutable across alternative solvers and weights.
        cfg['magnitude']['output_file']=str(folder/'catalog_relocated.csv')
    if stage=='bootstrap':
        s.update(relocation_dir=cfg['relocate']['work_dir'],
                 catalog_file=chosen['relocate']['magnitude']['output_file'])
    lineage[stage]=name
    extra['note']=base.get('versions',{}).get('notes',{}).get(stage,'')
    from pyquakeloc.model_spec import stage_model
    manifest=stage_model(cfg,stage).get('manifest_file')
    if manifest and Path(manifest).is_file():extra['velocity_manifest']=yaml.safe_load(Path(manifest).read_text())
    cfg['_experiment']=dict(stage=stage,version=name,sources=sources,lineage=lineage,**extra)
    if stage=='relocate' and not named_differentials(cfg):
        from pyquakeloc.differential_versions import configure
        configure(cfg)
    return cfg


def plan(base,start,end,resume=False):
    from pyquakeloc import provenance
    first,last=STAGES.index(start),STAGES.index(end)
    if first>last:raise ValueError('The first stage must not follow the last stage.')
    jobs=[];providers={};changed=set()
    for stage in STAGES[first:last+1]:
        if not enabled(base,stage):
            if stage==start==end:
                raise ValueError(f'{stage} is disabled in this project.')
            continue
        chosen={}
        for parent in parents(base,stage):
            producer=select(base,parent,providers)
            def compatible(candidate):
                lineage=dict(candidate.get('_experiment',{}).get('lineage',{}))
                for prior in chosen.values():
                    known=prior.get('_experiment',{}).get('lineage',{})
                    if any(k in known and known[k]!=v for k,v in lineage.items()):return False
                return True
            choice=base.get('versions',{}).get('inputs',{}).get(parent,DEFAULT_VERSION)
            if parent not in ('ct','cc') and choice in ('auto','latest') and not compatible(producer):
                planned=providers.get(parent)
                candidates=(load(base,parent,row['name']) for row in reversed(entries(base,parent))
                            if planned is None or row['name']!=version_of(planned))
                producer=next((c for c in candidates if compatible(c)),producer)
            chosen[parent]=producer
        requested=base['versions']['outputs'].get(stage,DEFAULT_VERSION)
        name=DEFAULT_VERSION if requested=='new' else safe_name(requested)
        cfg=context(base,stage,name,chosen)
        record=receipt(base,stage,name)
        if directory(base,stage,name).exists() and not record.is_file():
            raise ValueError(f'Output folder {stage}/{name} exists without a version receipt. Choose a new name to preserve its files.')
        upstream_changed=any(parent in changed and producer is providers.get(parent)
                             for parent,producer in chosen.items())
        reuse=False
        keep_partial=False
        if resume and not upstream_changed and record.is_file():
            old=json.loads(record.read_text())
            if old.get('config_sha256')==provenance.config_digest(cfg,stage):
                if old.get('status')=='complete':
                    try:reuse=provenance.verify(cfg,stage)
                    except (ValueError,OSError,KeyError):pass
                elif old.get('status') in ('running','failed'):
                    keep_partial=True
        if not reuse:changed.add(stage)
        jobs.append(dict(stage=stage,version=name,config=cfg,reuse=reuse,keep_partial=keep_partial))
        providers[stage]=cfg
    return jobs


def show_plan(jobs):
    for job in jobs:
        cfg=job['config'];source=', '.join(k+'/'+v for k,v in cfg['_experiment']['sources'].items()) or 'external waveforms / picks'
        mode='reuse' if job['reuse'] else 'continue' if job['keep_partial'] else (
            'replace' if receipt(cfg,job['stage'],job['version']).exists() else 'new computation')
        print(f'  {job["stage"]} -> {job["version"]} | {mode} | inputs: {source}',flush=True)


def list_versions(config):
    for stage in STAGES:
        rows=entries(config,stage,complete_only=False)
        if not rows:continue
        print(stage+':')
        for row in rows:
            saved=row['record'].get('resolved_config',{});exp=saved.get('_experiment',{})
            source=', '.join(k+'/'+v for k,v in exp.get('sources',{}).items()) or 'external / legacy'
            method=saved.get('associate',{}).get('engine','') if stage=='associate' else ''
            print(f'  {row["name"]:18s} {row["status"]:10s} {method:8s} inputs: {source}')


def migrate_legacy(config,write=True):
    """Adopt only audited legacy signatures and unchanged artifacts, in place."""
    path=root(config)/'resolved_config.yaml'
    if not path.is_file():return {}
    upgrades={}
    saved=yaml.safe_load(path.read_text())
    compat=Path(__file__).with_name('defaults')/'receipt_compat.json'
    signatures=json.loads(compat.read_text()) if compat.exists() else []
    from pyquakeloc import provenance
    for stage in STAGES:
        target=receipt(config,stage,'base')
        if not target.exists():continue
        record=json.loads(target.read_text())
        if record.get('status')!='complete' or record.get('resolved_config'):continue
        matched=False
        for signature in signatures:
            source=dict(signature['common']);source.update(signature['extras'].get(stage,{}))
            scope={'stage':saved[stage],'region':saved['region'],'runtime':saved['runtime'],'integration_source':source}
            if stage in {'associate','absolute','relocate'}:scope['velocity_model']=saved['velocity_model']
            digest=hashlib.sha256(json.dumps(scope,sort_keys=True,default=str).encode()).hexdigest()
            if digest==record.get('config_sha256'):matched=True;break
        if not matched:continue
        try:
            if any(provenance.snapshot(record[k])!=record[k] for k in ('inputs','outputs')):continue
        except OSError:continue
        frozen=copy.deepcopy(saved)
        def ancestry(item):
            result={item:'base'}
            for parent in provenance.dependencies(saved,item):result.update(ancestry(parent))
            return result
        frozen['_experiment']=dict(stage=stage,version='base',sources={p:'base' for p in provenance.dependencies(saved,stage)},lineage=ancestry(stage))
        record.update(schema_version=2,legacy_config_sha256=record['config_sha256'],
                      config_sha256=provenance.config_digest(frozen,stage),resolved_config=frozen,
                      completed_at=datetime.now(timezone.utc).isoformat(),migration='audited legacy signature and input/output hashes')
        upgrades[stage]=record
        if write:atomic_json(target,record)
    return upgrades


@contextmanager
def replace_output(config,stage,version,keep_partial):
    folder=directory(config,stage,version)
    record=receipt(config,stage,version)
    if keep_partial or not record.is_file():
        if folder.exists() and not keep_partial:
            raise ValueError(f'Output folder {folder} exists without a version receipt.')
        yield folder,None
        return

    folder.parent.mkdir(parents=True,exist_ok=True)
    backup=Path(mkdtemp(dir=folder.parent,prefix=f'.{version}-previous-'))
    previous=backup/'output'
    try:
        shutil.copy2(record,backup/'receipt.json')
        if folder.exists():folder.rename(previous)
    except BaseException:
        shutil.rmtree(backup)
        raise
    try:
        yield folder,previous
    except BaseException:
        failed_log=folder/'run.log'
        if failed_log.is_file():
            diagnostic=record.with_suffix('.failed.log')
            try:
                shutil.copy2(failed_log,diagnostic)
            except OSError:
                pass
            else:
                print(f'Failed attempt log: {diagnostic}',flush=True)
        if folder.exists():shutil.rmtree(folder)
        if previous.exists():previous.rename(folder)
        (backup/'receipt.json').replace(record)
        shutil.rmtree(backup)
        raise
    else:
        shutil.rmtree(backup)


def run(config,start,end,resume=False,dry=False):
    from pyquakeloc.pipeline import run_pipeline,pipeline_lock
    from pyquakeloc.cli import snapshot
    from pyquakeloc.runs import record_run
    from contextlib import nullcontext
    with nullcontext() if dry else pipeline_lock(config):
        previous=root(config)/'resolved_config.yaml'
        if previous.is_file():
            saved=yaml.safe_load(previous.read_text())
            if saved['project']['name']!=config['project']['name']:
                raise ValueError('This results folder belongs to another project. Choose its original settings or another results folder.')
        if not dry:migrate_legacy(config)
        if dry:
            jobs=plan(config,start,end,resume)
        else:
            from pyquakeloc.user_io import activity
            with activity('Checking saved stage versions'):
                jobs=plan(config,start,end,resume)
        print('Stage version plan:',flush=True);show_plan(jobs)
        if dry:
            for job in jobs:
                path=directory(job['config'],job['stage'],job['version'])/'parameters.yaml'
                if job['stage'] in ('ct','cc'):
                    print(f"  {job['stage']} settings and output: {path}")
                else:
                    run_pipeline(job['config'],path,job['stage'],job['stage'],True,resume=False)
            return
        snapshot(config,allow_update=True)
        record_run(config,'running',first_stage=start,last_stage=end)
        try:
            for job in jobs:
                cfg=job['config'];stage=job['stage'];version=job['version']
                if job['reuse']:
                    print(f'{stage}/{version} | reused verified outputs',flush=True);continue
                parent_stages=parents(cfg,stage)
                if parent_stages:
                    print(f'Preparing {stage}/{version} inputs',flush=True)
                    from pyquakeloc.user_io import activity
                    with activity(f'Checking saved inputs for {stage}/{version}'):
                        verification_cache={}
                        for parent in parent_stages:
                            if not __import__('pyquakeloc.provenance',fromlist=['verify']).verify(cfg,parent,verification_cache):
                                raise ValueError(f'Missing verified {parent} input for {stage}/{version}.')
                with replace_output(cfg,stage,version,job['keep_partial']) as (folder,previous):
                    from pyquakeloc.provenance import config_digest
                    atomic_json(receipt(cfg,stage,version),dict(status='running',resolved_config=cfg,
                                                               config_sha256=config_digest(cfg,stage)))
                    folder.mkdir(parents=True,exist_ok=True)
                    path=folder/'parameters.yaml'
                    path.write_text(yaml.safe_dump(cfg,sort_keys=False,allow_unicode=True))
                    if stage=='magnitude':
                        response=Path(cfg['_experiment']['response_source'])
                        if previous is not None and response.is_relative_to(folder):
                            response=previous/response.relative_to(folder)
                        if not response.is_file() and cfg['magnitude'].get('response_download',{}).get('enabled'):
                            for row in reversed(entries(cfg,'magnitude')):
                                old=row['record'].get('resolved_config',{})
                                if old.get('_experiment',{}).get('response_provider')==cfg['_experiment']['response_provider']:
                                    candidate=Path(old['magnitude']['response_file'])
                                    if candidate.is_file():response=candidate;break
                        destination=Path(cfg['magnitude']['response_file'])
                        if response.is_file() and response.resolve()!=destination.resolve():
                            shutil.copyfile(response,destination)
                    if stage=='relocate' and cfg['_experiment'].get('magnitude_input'):
                        destination=Path(cfg['magnitude']['output_file']);destination.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copyfile(cfg['_experiment']['magnitude_input'],destination)
                    print(f'Executing {stage}/{version}',flush=True)
                    if stage in ('ct','cc'):
                        from pyquakeloc.differential_stage import run as run_differential
                        run_differential(cfg,path,stage)
                    else:
                        run_pipeline(cfg,path,stage,stage,resume=False,lock_held=True)
            record_run(config,'complete',first_stage=start,last_stage=end,versions={j['stage']:j['version'] for j in jobs})
            atomic_json(root(config)/'manifests/last_selection.json',{j['stage']:j['version'] for j in jobs})
            print('Results: '+str(root(config)),flush=True)
        except BaseException as exc:
            record_run(config,'interrupted' if isinstance(exc,KeyboardInterrupt) else 'failed',error=str(exc))
            raise
