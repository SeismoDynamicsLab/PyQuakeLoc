"""Public SeisBench picker choices and their default pretrained weight names."""

PICKER_WEIGHTS = {
    'PhaseNet': 'stead',
    'EQTransformer': 'stead',
    'OBSTransformer': 'obst2024',
}


def pretrained_name(model, value='auto'):
    if model not in PICKER_WEIGHTS:
        raise ValueError('methods.picker must be one of: '+', '.join(PICKER_WEIGHTS))
    if value is None or value == 'auto':
        return PICKER_WEIGHTS[model]
    if not isinstance(value, str) or not value.strip():
        raise ValueError('methods.pretrained must be auto or a non-empty SeisBench weight name.')
    # Catch the common leftover when switching the earlier default configuration.
    if model == 'OBSTransformer' and value == 'stead':
        raise ValueError('OBSTransformer uses obst2024 weights, not the PhaseNet/EQTransformer stead weights. Set methods.pretrained to auto or obst2024.')
    return value
