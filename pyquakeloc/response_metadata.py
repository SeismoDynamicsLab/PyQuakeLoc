"""Acquire response-level StationXML at the magnitude stage boundary."""
from pathlib import Path
import uuid
from pyquakeloc.contracts import waveform_files


def ensure(config,client_factory=None):
    stage=config['magnitude'];options=stage.get('response_download',{})
    if not options.get('enabled',False):return
    import obspy
    from obspy import Inventory,UTCDateTime
    from obspy.clients.fdsn import Client
    output=Path(stage['response_file'])
    inventory=obspy.read_inventory(str(output)) if output.is_file() else Inventory(networks=[],source='PyQuakeLoc response acquisition')
    requirements={}
    begin,end=UTCDateTime(config['region']['start_time']),UTCDateTime(config['region']['end_time'])
    for path in waveform_files(config,directory=stage['waveform_dir']):
        for trace in obspy.read(str(path),headonly=True):
            left=max(begin,trace.stats.starttime);right=min(end,trace.stats.endtime)
            if right<left:continue
            key=(trace.stats.network,trace.stats.station,trace.stats.location,trace.stats.channel)
            requirements.setdefault(key,[]).extend([left,right])
    if not requirements:raise ValueError('No waveform channels available for instrument-response acquisition.')
    missing=[]
    for key,epochs in requirements.items():
        try:
            for epoch in epochs:
                response=inventory.get_response('.'.join(key),epoch)
                if not response.response_stages:raise ValueError('Response has no stages')
        except Exception:missing.append(key)
    if not missing:
        print(f'Instrument responses | reused {output}',flush=True);return
    provider=options.get('provider','auto')
    if provider=='auto':provider=config['download']['provider']
    if not provider or not provider.strip():
        raise ValueError('Choose a Response service in Instrument responses, or set the waveform FDSN service.')
    client=(client_factory or Client)(provider,timeout=120)
    downloaded=Inventory(networks=[],source=f'PyQuakeLoc FDSN {provider}')
    for index,(network,station,location,channel) in enumerate(sorted(missing),1):
        print(f'Instrument responses [{index}/{len(missing)}] {network}.{station}.{location}.{channel}',flush=True)
        downloaded+=client.get_stations(network=network,station=station,location=location or '--',
            channel=channel,starttime=begin,endtime=end,level='response')
    # Validate every requested identity before replacing the destination.
    for key in missing:
        for epoch in requirements[key]:
            response=downloaded.get_response('.'.join(key),epoch)
            if not response.response_stages:raise ValueError(f'Incomplete response returned for {".".join(key)}')
    for network in inventory:
        for station in network:
            station.channels=[c for c in station.channels if (network.code,station.code,c.location_code,c.code) not in missing]
    inventory+=downloaded
    output.parent.mkdir(parents=True,exist_ok=True)
    temporary=output.with_name(output.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        inventory.write(str(temporary),format='STATIONXML',validate=True)
        temporary.replace(output)
    finally:temporary.unlink(missing_ok=True)
    print(f'Instrument responses | saved {output}',flush=True)
