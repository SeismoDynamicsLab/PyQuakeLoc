"""Configuration and process contracts for the standalone launcher preview."""
from __future__ import annotations
import copy
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import shlex
import sys
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import LiteralScalarString

STAGES = [('download','Download waveforms'),('pick','Phase picking'),('associate','Event association'),
          ('absolute','Absolute location'),('magnitude','Magnitude calculation'),('absolute_uncertainty','Location quality'),
          ('ct','CT (ph2dt)'),('cc','CC (cross-correlation)'),
          ('relocate','Relative location (hypoDD)'),('bootstrap','Bootstrap')]
PATH_FIELDS = {'project.output_dir','inputs.waveform_dir','inputs.station_file',
               'inputs.response_file','inputs.picks_dir','inputs.model_cache_dir',
               'velocity_model.file','velocity_model.station_delays_file'}


def yaml_engine():
    y = YAML()
    y.preserve_quotes = True
    y.allow_duplicate_keys = False
    y.width = 110
    return y


def read_document(path):
    with Path(path).open(encoding='utf-8') as stream:
        doc = yaml_engine().load(stream)
    if not isinstance(doc, dict):
        raise ValueError(f'Configuration must be a mapping: {path}')
    return doc


def dump_document(doc):
    stream = io.StringIO()
    yaml_engine().dump(doc, stream)
    return stream.getvalue()


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(text, encoding='utf-8')
    if path.exists():
        temporary.chmod(path.stat().st_mode & 0o777)
    temporary.replace(path)


def lookup(doc, path):
    for key in path.split('.'):
        doc = doc[key]
    return doc


def assign(doc, path, value):
    keys = path.split('.')
    for key in keys[:-1]:
        doc = doc[key]
    if isinstance(value, str) and '\n' in value:
        value = LiteralScalarString(value.rstrip() + '\n')
    doc[keys[-1]] = value


def resolve_path(value, folder):
    if value in (None, ''):
        return None
    path = Path(os.path.expandvars(os.path.expanduser(str(value))))
    return path.resolve() if path.is_absolute() else (Path(folder) / path).resolve()


def version_value(path, value):
    from pyquakeloc.versions import DEFAULT_VERSION
    name = value.strip()
    if path.startswith('versions.outputs.'):
        return DEFAULT_VERSION if name in ('', 'new') else name
    return (differential_input_name(name) if path.endswith(('.ct', '.cc')) else name or DEFAULT_VERSION)


STAGE_NAMES = dict(STAGES)
STAGE_ORDER = tuple(STAGE_NAMES)
DIFFERENTIAL_STAGES = ('ct', 'cc')
DIFFERENTIAL_VERSION = 'differentials'
RELATIVE_STEPS = (*DIFFERENTIAL_STAGES, 'relocate')
MAIN_STAGES = [(key, 'Relative location' if key == 'relocate' else title)
               for key, title in STAGES if key not in ('ct', 'cc')]
RELATIVE_MODES = {'full': 'Run all steps', 'solver': 'Run hypoDD only', 'custom': 'Choose steps'}
RELATIVE_TITLES = {'ct': 'CT (ph2dt)', 'cc': 'CC (cross-correlation)', 'relocate': 'hypoDD'}


def relative_step_options(basic):
    if not basic['versions'].get('enabled', True) or not basic['stages'].get('relative', True):
        return ('relocate',)
    if basic['stages'].get('cross_correlation', False):
        return RELATIVE_STEPS
    return ('ct', 'relocate')


def selected_run_range(basic, first, last, mode, first_step, last_step):
    steps = relative_step_options(basic)
    if first == last == 'relocate':
        if mode == 'full':
            return steps[0], steps[-1]
        if mode == 'solver':
            return 'relocate', 'relocate'
    if first == 'relocate':
        first = first_step if first_step in steps else steps[0]
    if last == 'relocate':
        last = last_step if last_step in steps else steps[-1]
    return first, last


def relative_range_summary(basic, span):
    first,last=map(STAGE_ORDER.index,span)
    return ' → '.join(RELATIVE_TITLES[step] for step in STAGE_ORDER[first:last+1]
                      if step in relative_step_options(basic))


def named_input_version(name, available):
    from pyquakeloc.versions import DEFAULT_VERSION
    if name == 'auto' and DEFAULT_VERSION in available:
        return DEFAULT_VERSION
    if name in ('auto', 'latest'):
        return available[-1] if available else DEFAULT_VERSION
    return name


def named_input_choices(current, available):
    from pyquakeloc.versions import DEFAULT_VERSION
    return list(dict.fromkeys([DEFAULT_VERSION, current, *available]))


def run_version_rows(basic, first, last):
    from pyquakeloc.versions import STAGES as order, enabled, parents
    data,optional=basic['inputs'],basic['stages']
    active=dict(download=data['mode']=='fdsn',pick=not data.get('picks_dir'),associate=True,absolute=True,
                magnitude=optional.get('magnitude',True),absolute_uncertainty=optional.get('quality',True),
                relocate=optional.get('relative',True),bootstrap=optional.get('bootstrap',False))
    flags={stage:{'enabled':value} for stage,value in active.items()}
    flags['versions']=basic['versions']
    flags['relocate']['cross_correlation']={'enabled':optional.get('cross_correlation',False)}
    if not basic['versions'].get('enabled',True):return []
    start,end=order.index(first),order.index(last)
    rows=[]
    for stage in order[start:end+1]:
        if not enabled(flags,stage):continue
        rows.append((stage,parents(flags,stage)))
    return rows


def output_preferences(settings):
    from pyquakeloc.versions import DEFAULT_VERSION
    outputs = settings['outputs']
    saved = settings.get('launcher', {})
    default = saved.get('default_output')
    try:
        default = output_name(default) if isinstance(default, str) else None
    except ValueError:
        default = None
    if default is None:
        names = [name for stage,name in outputs.items() if stage not in DIFFERENTIAL_STAGES]
        default = max(dict.fromkeys(names), key=lambda name: (names.count(name), name == DEFAULT_VERSION),
                      default=DEFAULT_VERSION)
    custom = saved.get('custom_stages', [])
    if not isinstance(custom, list):
        custom = []
    return default, [stage for stage, name in outputs.items()
                     if stage not in DIFFERENTIAL_STAGES and (stage in custom or name != default)]


def output_name(name):
    from pyquakeloc.versions import DEFAULT_VERSION, safe_name
    name = safe_name(name.strip() or DEFAULT_VERSION)
    if name.lower() in ('auto', 'latest', 'new', 'base'):
        raise ValueError('Enter a version name such as v1 or v2.')
    return name


def differential_input_name(name):
    if name == 'base':
        return name
    return output_name(name)


def sync_differential_versions(settings):
    for stage in DIFFERENTIAL_STAGES:
        name = settings['outputs'].get(stage, 'v1')
        try:
            name = output_name(name)
        except (AttributeError, ValueError):
            name = 'v1'
        settings['outputs'][stage] = name
        try:
            settings['inputs'][stage] = differential_input_name(settings['inputs'].get(stage, 'v1'))
        except (AttributeError, ValueError):
            settings['inputs'][stage] = 'v1'


def apply_default_output(settings, name):
    name = output_name(name)
    custom = stage_version_rows(settings)
    for stage in settings['outputs']:
        if stage not in custom and stage not in DIFFERENTIAL_STAGES:
            settings['outputs'][stage] = name
    settings.setdefault('launcher', {}).update(default_output=name,custom_stages=custom)


def stage_version_label(stage):
    return 'CT / CC' if stage == DIFFERENTIAL_VERSION else STAGE_NAMES[stage]


def stage_version_rows(settings):
    _, custom = output_preferences(settings)
    configured = settings.get('launcher', {}).get('custom_stages', [])
    if not isinstance(configured, list):
        configured = []
    if any(stage in configured or settings['outputs'][stage] != 'v1' for stage in DIFFERENTIAL_STAGES):
        return [*DIFFERENTIAL_STAGES, *custom]
    return custom


def stage_version_choices(settings, rows):
    custom = stage_version_rows(settings)
    active = {stage for stage,_ in rows}
    choices = [stage for stage,_ in rows if stage not in custom and stage not in DIFFERENTIAL_STAGES]
    if 'ct' in active and 'ct' not in custom:
        position = choices.index('relocate') if 'relocate' in choices else len(choices)
        choices.insert(position, DIFFERENTIAL_VERSION)
    return choices


def show_differential_versions(settings):
    launcher = settings.setdefault('launcher', {})
    launcher['custom_stages'] = list(dict.fromkeys([*stage_version_rows(settings), *DIFFERENTIAL_STAGES]))


def set_stage_output(settings, stage, name=None):
    if stage in DIFFERENTIAL_STAGES:
        version = 'v1' if name is None else output_name(name)
        show_differential_versions(settings)
        settings['outputs'][stage] = version
        return
    default, _ = output_preferences(settings)
    custom = stage_version_rows(settings)
    if name is None:
        settings['outputs'][stage] = default
        custom = [key for key in custom if key != stage]
    else:
        settings['outputs'][stage] = output_name(name)
        if stage not in custom:
            custom.append(stage)
    settings.setdefault('launcher', {}).update(default_output=default,custom_stages=custom)


def stage_output_prefix(stage):
    from pyquakeloc.versions import FOLDERS
    return FOLDERS[stage] + '/'


def relative_stage_message(rows, settings):
    planned = {stage for stage, _ in rows}
    if {'relocate', 'bootstrap'} <= planned and 'relocate' in output_preferences(settings)[1]:
        return f"Bootstrap reads {stage_output_prefix('relocate')}{settings['outputs']['relocate']}."
    return ''


def version_scope(basic, config_dir):
    rows = run_version_rows(basic, 'download', 'bootstrap')
    return rows, run_output_versions(basic, config_dir, rows)


def saved_output_names(settings, inventory, stages):
    names = {'v1'}
    for stage in stages:
        names.add(settings['outputs'][stage])
        names.update(inventory[0].get(stage, ()))
    return sorted(name for name in names if name.lower() not in ('auto','latest','new','base'))


def run_output_versions(basic, config_dir, rows):
    from pyquakeloc.versions import FOLDERS, entries
    from launcher.output_location import results_directory
    folder = results_directory(basic,config_dir)
    existing, untracked = {}, {}
    for stage, _ in rows:
        existing[stage], untracked[stage] = set(), set()
        if folder is None:
            continue
        config = {'project': {'output_dir': str(folder)}}
        existing[stage] = {row['name'] for row in entries(config, stage, complete_only=False)
                           if row['name'] != 'base'}
        stage_folder = folder / FOLDERS[stage]
        if stage_folder.is_dir():
            untracked[stage] = {path.name for path in stage_folder.iterdir() if path.is_dir()} - existing[stage]
    return existing, untracked


def next_run_version(settings, rows, inventory, draft):
    existing, untracked = inventory
    stages = [stage for stage,_ in rows if len(rows) == 1 or stage not in DIFFERENTIAL_STAGES]
    names = {settings['outputs'][stage].lower() for stage in stages}
    names.update(name.lower() for group in (existing, untracked)
                 for stage in stages for name in group.get(stage, ()))
    selected = draft.strip().lower()
    names.add(selected)
    suffix = selected.removeprefix('v')
    number = 2
    if selected.startswith('v') and suffix.isascii() and suffix.isdigit() and len(suffix) <= 6:
        number = max(number, int(suffix) + 1)
    while f'v{number}' in names:
        number += 1
    return f'v{number}'


def run_output_name(settings, rows):
    if len(rows) == 1:
        return settings['outputs'][rows[0][0]]
    return output_preferences(settings)[0]


def apply_run_output(settings, rows, name):
    if len(rows) == 1:
        set_stage_output(settings, rows[0][0], name)
    else:
        apply_default_output(settings, name)


def run_output_message(rows, settings, inventory, *, resume=False, preview=False):
    existing, untracked = inventory
    blocked, replaced, names = [], [], []
    for stage, _ in rows:
        name = settings['outputs'][stage]
        names.append(name)
        label = f'{STAGE_NAMES[stage]} {name}'
        if name in untracked.get(stage, ()):
            blocked.append(label)
        if name in existing.get(stage, ()):
            replaced.append(label)
    if blocked:
        return f"Choose another version. {'; '.join(blocked)} already has a folder without a version record."
    if preview:
        return 'Preview only. Results will be left as they are.'
    if replaced:
        target = '; '.join(replaced)
        if resume:
            return f'Resume will keep verified results and rerun the rest ({target}).'
        return f'This run will replace existing results for {target}.'
    if len(set(names)) == 1:
        return f'This run will save to {names[0]} and keep existing results.'
    return 'This run will keep existing results. View paths lists the output folders.'


def run_version_inputs(rows):
    planned = {stage for stage, _ in rows}
    return list(dict.fromkeys(source for _, sources in rows for source in sources if source not in planned))


def editable_run_inputs(rows):
    return run_version_inputs(rows)


def run_version_config(basic, rows, config_dir):
    """Freeze the named inputs shown in the launcher and use fresh results within the range."""
    result = copy.deepcopy(basic)
    settings = result['versions']
    sync_differential_versions(settings)
    for stage in editable_run_inputs(rows):
        choices = completed_version_choices(basic, config_dir, stage)
        settings['inputs'][stage] = named_input_version(settings['inputs'][stage], choices)
    for stage, _ in rows:
        settings['inputs'][stage] = settings['outputs'][stage]
    return result


def run_version_summary(rows, settings, available):
    from pyquakeloc.versions import FOLDERS

    def folder(stage, name):
        return FOLDERS[stage] if name == 'base' else f'{FOLDERS[stage]}/{name}'

    reads = []
    for stage in run_version_inputs(rows):
        choices = available.get(stage, [])
        name = named_input_version(settings['inputs'][stage], choices)
        suffix = '' if name in choices else ' (missing)'
        reads.append(folder(stage, name) + suffix)
    writes = [folder(stage, settings['outputs'][stage]) for stage, _ in rows]
    return reads, writes


def completed_version_choices(basic, config_dir, stage):
    from pyquakeloc.versions import available
    from launcher.output_location import results_directory
    folder=results_directory(basic,config_dir)
    if folder is None:return []
    return [name for name in available({'project':{'output_dir':str(folder)}},stage)
            if name not in ('auto','latest')]


class Bundle:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.basic = read_document(self.path)
        if self.basic.get('format') != 'pyquakeloc.project.1.2':
            raise ValueError('This preview opens PyQuakeLoc 1.0 basic YAML configurations.')
        source=self.basic.setdefault('download',{})
        for key,value in {'provider':'','networks':['*'],'channels':['HH?','EH?']}.items():source.setdefault(key,value)
        selection=self.basic.setdefault('velocity_model',{}).setdefault('stages',{})
        for stage in ('associate','absolute','relocate'):selection.setdefault(stage,'shared')
        from pyquakeloc.versions import DEFAULT_VERSION, defaults
        versions=defaults()
        for section,value in self.basic.get('versions',{}).items():
            if section in ('enabled','launcher'):versions[section]=value
            else:versions[section].update(value)
        for stage,name in versions['outputs'].items():
            if name=='new':versions['outputs'][stage]=DEFAULT_VERSION
        sync_differential_versions(versions)
        if 'launcher' in versions:
            launcher=versions['launcher']
            if 'differential_version' in launcher:
                launcher.pop('differential_version')
                show_differential_versions(versions)
            default,_=output_preferences(versions)
            launcher.update(default_output=default,custom_stages=stage_version_rows(versions))
        self.basic['versions']=versions
        self.advanced_path = resolve_path(self.basic.get('advanced'), self.path.parent)
        self.advanced = read_document(self.advanced_path) if self.advanced_path else None
        legacy_response = (self.advanced or {}).get('magnitude', {}).get('response_download', {})
        self.basic['inputs'].setdefault('response_provider', legacy_response.get('provider', 'auto'))
        self.original_text = {self.path: self.path.read_text()}
        if self.advanced_path:
            self.original_text[self.advanced_path] = self.advanced_path.read_text()

    def copied(self):
        return copy.deepcopy(self.basic), copy.deepcopy(self.advanced)

    def rebased_basic(self, basic, folder):
        basic = copy.deepcopy(basic)
        for name in PATH_FIELDS:
            try:value = lookup(basic, name)
            except KeyError:continue
            if value not in (None, ''):
                assign(basic, name, os.path.relpath(resolve_path(value, self.path.parent), folder))
        return basic

    def rebased_advanced(self, advanced, folder):
        advanced = copy.deepcopy(advanced)
        source = self.advanced_path.parent if self.advanced_path else self.path.parent
        keys = {'root', 'python', 'file', 'catalog_input', 'assignments_input',
                'ph2dt_input', 'relocation_input', 'run_input_template'}
        def visit(value, key=''):
            if isinstance(value, dict):
                for name in value:
                    value[name] = visit(value[name], name)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    value[index] = visit(item, key)
            elif isinstance(value, str) and value and (key in keys or key.endswith(('_file', '_path', '_dir'))):
                if key == 'python' and '/' not in value:
                    return value
                if key == 'magnitude_file' and value == 'auto':
                    return value
                return os.path.relpath(resolve_path(value, source), folder)
            return value
        return visit(advanced)

    def export(self, folder, basic, advanced, *, new_output=False):
        """Save a project using relative paths to the existing input locations."""
        folder = Path(folder).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        if any(folder.iterdir()):
            raise ValueError('Choose a new empty project directory.')
        basic = self.rebased_basic(basic, folder)
        if new_output:
            basic['project']['output_dir'] = 'results'
        if advanced is not None:
            basic['advanced'] = 'advanced.yaml'
            advanced = self.rebased_advanced(advanced, folder)
            atomic_write(folder / 'advanced.yaml', dump_document(advanced))
        else:
            basic['advanced'] = None
        atomic_write(folder / 'basic.yaml', dump_document(basic))
        return folder / 'basic.yaml'

    def save(self, basic, advanced):
        """Reject stale editors before writing files modified by another program."""
        for path, original in self.original_text.items():
            if path.read_text() != original:
                raise ValueError(f'File changed outside this window; reopen it first: {path}')
        updates = []
        if self.advanced_path and advanced is not None:
            updates.append((self.advanced_path, dump_document(advanced)))
        updates.append((self.path, dump_document(basic)))
        written = []
        try:
            for path, text in updates:
                atomic_write(path, text)
                written.append(path)
        except OSError:
            for path in reversed(written):
                atomic_write(path, self.original_text[path])
            raise
        self.__init__(self.path)

    def snapshot(self, sessions, basic, advanced):
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        return self.export(Path(sessions) / stamp, basic, advanced)


def initial_project(package, target):
    target = Path(target)
    if (target / 'basic.yaml').exists():
        return target / 'basic.yaml'
    source = Path(package) / 'data/demo/quick.yaml'
    bundle = Bundle(source if source.exists() else Path(package) / 'config/basic.yaml')
    basic, advanced = bundle.copied()
    basic['project']['name'] = 'launcher_preview'
    return bundle.export(target, basic, advanced, new_output=True)


def command(python, config, *, action='run', first='associate', last='bootstrap', dry=False, resume=False):
    if first not in dict(STAGES) or last not in dict(STAGES):
        raise ValueError('Unknown pipeline stage')
    order = [key for key, _ in STAGES]
    if order.index(first) > order.index(last):
        raise ValueError('The first stage must not follow the last stage.')
    args = [str(python), '-u', '-m', 'pyquakeloc', action, '--config', str(config)]
    if action == 'run':
        args += ['--from', first, '--to', last, '--progress', 'always']
        if dry:
            args.append('--dry-run')
        if resume:
            args.append('--resume')
    elif action == 'validate':
        args.append('--check-paths')
    return args


def display_command(args):
    return shlex.join(args)
