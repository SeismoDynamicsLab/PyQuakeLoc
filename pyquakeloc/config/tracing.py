"""Track configured values and generated values through configuration resolution."""
import copy


def leaves(value, prefix=''):
    for key, child in value.items():
        dotted=f'{prefix}.{key}' if prefix else key
        if isinstance(child,dict) and child:
            yield from leaves(child,dotted)
        else:
            yield dotted,child


def record_layer(history, value, source, kind='configured'):
    for key,child in leaves(value):
        history.setdefault(key,[]).append({'source':str(source),'kind':kind,'value':copy.deepcopy(child)})


def record_value(history, key, value, source, kind='derived'):
    history.setdefault(key,[]).append({'source':str(source),'kind':kind,'value':copy.deepcopy(value)})


def get_value(config, key):
    value=config
    for part in key.split('.'):
        if not isinstance(value,dict) or part not in value:
            raise ValueError(f'Unknown parameter: {key}')
        value=value[part]
    return value


def explain(config, key=None):
    """Return effective values and their ordered source histories."""
    history=config['_meta']['parameter_sources']
    keys=[key] if key else sorted(history)
    return {name:{'effective_value':get_value(config,name),'history':history.get(name,[])} for name in keys}
