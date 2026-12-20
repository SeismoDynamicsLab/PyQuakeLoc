"""GaMMA 1.15 adapter: preserved time corrections, measured scores, audited picks."""
from __future__ import annotations
import argparse
from copy import deepcopy
from importlib.metadata import version
import json
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from pyproj import Proj
import yaml

from pyquakeloc.contracts import load_module, csv_atomic, atomic_json, digest_file
from pyquakeloc.progress import emit
from pyquakeloc.gamma_quality import select_unique_phases


def time_corrections(config, picks):
    """Observed = origin + velocity-table time + affine S offset + station delay."""
    values=np.zeros(len(picks))
    from pyquakeloc.model_spec import stage_model
    manifest=stage_model(config,'associate').get('manifest_file')
    if manifest:
        from pyquakeloc.model_spec import read_spec
        spec=read_spec(manifest,stage_model(config,'associate').get('type'))
        sw=spec['s_wave']
        if sw['representation']=='affine_p_travel_time':
            values += np.where(picks.phase_type.to_numpy()=='s',float(sw.get('offset_s',0)),0.)
    path=config['associate'].get('station_delays_file')
    if path:
        table=pd.read_csv(path)
        delays={(str(r.station),str(r.phase).lower()):float(r.delay_s) for r in table.itertuples()}
        values += np.array([delays.get(('.'.join(str(s).split('.')[:2]),ph),0.)
                            for s,ph in zip(picks.station_id,picks.phase_type)])
    return values


def make_settings(config, stations, projection):
    from gamma.seismic_ops import initialize_eikonal
    g=config['associate']['gamma'];r=config['region'];lat=r['center']['latitude'];lon=r['center']['longitude']
    radius=r['search_radius_km'];dlat=radius/111.19;dlon=radius/(111.19*np.cos(np.deg2rad(lat)))
    x=projection([lon-dlon,lon+dlon],[lat,lat])[0];y=projection([lon,lon],[lat-dlat,lat+dlat])[1]
    settings=dict(proj=projection,vel={'P':g['vp_km_s'],'S':g['vs_km_s']},
        xlim_km=[min(x),max(x)],ylim_km=[min(y),max(y)],zlim_km=g['depth_range_km'],
        bfgs_bounds=((min(x)-1,max(x)+1),(min(y)-1,max(y)+1),tuple(g['depth_range_km']),(None,None)),
        min_picks=g['minimum_picks'],min_p_picks=g['minimum_p_picks'],min_s_picks=g['minimum_s_picks'],
        min_stations=g['minimum_stations'],segment='dbscan' if g['use_dbscan'] else None,
        dbscan_eps=g['dbscan_eps_s'],dbscan_min_samples=g['dbscan_min_samples'],
        oversample_factor=g['oversample_factor'],initial_points=g['initial_points'],
        use_amplitude=g['use_amplitude'],max_residual_time=g['max_sigma_time_s'],
        max_residual_amplitude=g['max_sigma_amplitude'],covariance_prior=g['covariance_prior'],ncpu=g['ncpu'],
        min_station_support=g.get('min_station_support',.3))
    if g['velocity_model']=='eikonal':
        m=g['eikonal'];xs,ys=projection(stations.longitude.to_numpy(),stations.latitude.to_numpy())
        rmax=np.hypot(max(max(x)+1,xs.max())-min(min(x)-1,xs.min()),max(max(y)+1,ys.max())-min(min(y)-1,ys.min()))
        emit('Gamma travel-time tables')
        settings['eikonal']=initialize_eikonal(dict(vel={'Z':m['z_km'],'P':m['p_km_s'],'S':m['s_km_s']},
            h=m['grid_spacing_km'],rmax_km=rmax,zlim_km=g['depth_range_km'],station_z_km=stations.z_km.to_numpy()))
    else:settings['eikonal']=None
    return settings


def process(config,date):
    if version('GMMA')!='1.15.0':
        raise ValueError('This adapter requires GMMA==1.15.0; install requirements-gamma.txt in the active environment')
    from gamma.utils import association,refit_event
    from gamma.seismic_ops import calc_time
    root=Path(config['project']['root']);g=config['associate']['gamma'];stage=config['associate']
    module=load_module(root,'engines/3_associate/associate_gamma.py','gamma_input_helpers')
    helpers=module.load_pyocto_helpers();out=Path(stage['output_dir'])/date;out.mkdir(parents=True,exist_ok=True)
    source=Path(stage['picks_dir'])/date/'picks.csv';raw=pd.read_csv(source)
    day=pd.Timestamp(date,tz='UTC')
    raw['phase_time']=pd.to_datetime(raw.phase_time,utc=True,errors='coerce')
    raw['phase_type']=raw.phase_type.astype(str).str.lower().str.strip()
    raw=raw[raw.phase_time.notna() & raw.phase_type.isin(['p','s']) & raw.phase_score.ge(g['minimum_pick_score'])
            & raw.phase_time.ge(day) & raw.phase_time.lt(day+pd.Timedelta(days=1))].copy()
    # Preserve candidates until association supplies their own correctly indexed scores.
    stations=module.station_table(config,date,helpers).rename(columns={'id':'station_id'})
    stations=stations[stations.station_id.isin(raw.station_id)].drop_duplicates('station_id').copy()
    raw=raw[raw.station_id.isin(stations.station_id)].reset_index(drop=True)
    if raw.empty:raise RuntimeError(f'GaMMA detected no events for {date}')
    raw['pick_index']=raw.index
    if g['use_amplitude'] and (raw.phase_amplitude.le(0)|raw.phase_amplitude.isna()).any():
        raise ValueError('Gamma amplitude mode requires positive phase_amplitude for every pick')
    stations['z_km']=-stations.elevation.fillna(0)/1000
    helpers.export_stations_to_dat(stations.rename(columns={'station_id':'id'}),out/'station.dat',with_elevation=True)
    center=config['region']['center'];proj=Proj(f"+proj=aeqd +lon_0={center['longitude']} +lat_0={center['latitude']} +units=km")
    settings=make_settings(config,stations,proj)
    correction=time_corrections(config,raw);model_picks=raw.copy()
    model_picks['phase_time']=raw.phase_time-pd.to_timedelta(correction,unit='s')
    model_picks['time_correction_s']=correction
    csv_atomic(model_picks,out/'gamma_model_input.csv')
    emit('Gamma association')
    catalogs,assignments=association(model_picks[['station_id','phase_time','phase_type','phase_score','phase_amplitude']],
        stations[['station_id','longitude','latitude','z_km']],settings,method=g['method'])
    events=pd.DataFrame(catalogs);links=pd.DataFrame(assignments,columns=['pick_index','event_index','gamma_score'])
    if events.empty:raise RuntimeError(f'GaMMA detected no events for {date}')
    if not links.pick_index.isin(raw.index).all() or links.pick_index.duplicated().any():
        raise ValueError('GaMMA returned invalid or reused pick indices')
    links=links.merge(raw,on='pick_index',validate='one_to_one')
    if not np.isfinite(links.gamma_score).all():raise ValueError('Non-finite GaMMA density scores')
    xs,ys=proj(stations.longitude.to_numpy(),stations.latitude.to_numpy())
    station_xyz=dict(zip(stations.station_id,np.column_stack([xs,ys,stations.z_km])))
    vel={'p':settings['vel']['P'],'s':settings['vel']['S']}
    def event_arrays(event,rows):
        xyz=np.array([station_xyz[s] for s in rows.station_id]);ph=rows.phase_type.to_numpy()
        origin=pd.Timestamp(event['time'],tz='UTC')
        t=(model_picks.loc[rows.pick_index,'phase_time']-origin).dt.total_seconds().to_numpy()
        initial=np.array([event['x_km'],event['y_km'],event['z_km'],0.])
        data=t[:,None]
        if g['use_amplitude']:
            data=np.column_stack([t,np.log10(rows.phase_amplitude.to_numpy()*1e2)])
            initial=np.r_[initial,event['magnitude']]
        return xyz,ph,origin,initial,data
    for event in events.to_dict(orient='records'):
        mask=links.event_index.eq(event['event_index']);rows=links[mask]
        xyz,ph,origin,initial,data=event_arrays(event,rows)
        prediction=calc_time(initial[None,:4],xyz,ph,vel,settings['eikonal'])[:,0]
        links.loc[mask,'residual']=data[:,0]-prediction
    csv_atomic(events,out/'gamma_events_raw.csv');csv_atomic(links,out/'gamma_assignments_raw.csv')
    policy=g['output_deduplication'];removed=[]
    if policy['enabled']:
        links,rejected=select_unique_phases(links,float(policy['tolerance_s']),policy['conflict_policy'])
        removed.append(rejected)
    kept_events=[];kept_links=[]
    for number,event in enumerate(events.to_dict(orient='records'),1):
        rows=links[links.event_index.eq(event['event_index'])].copy()
        if rows.empty:continue
        if policy['enabled'] and policy['refit']:
            xyz,ph,origin,initial,data=event_arrays(event,rows)
            mask,loc,res=refit_event(initial,data,xyz,ph,rows.phase_score.to_numpy()[:,None],settings,vel)
            rejected=rows.loc[~mask].copy();rejected['reason']='refit_residual_rejected';removed.append(rejected)
            rows=rows.loc[mask].copy();rows['residual']=-res[mask,0]
            event.update(x_km=loc[0],y_km=loc[1],z_km=loc[2],time=(origin+pd.Timedelta(seconds=loc[3])).isoformat())
            event['longitude'],event['latitude']=proj(loc[0],loc[1],inverse=True)
        n_p=rows.phase_type.eq('p').sum();n_s=rows.phase_type.eq('s').sum()
        n_sta=rows.station_id.map(lambda s:'.'.join(str(s).split('.')[:2])).nunique()
        if len(rows)<g['minimum_picks'] or n_p<g['minimum_p_picks'] or n_s<g['minimum_s_picks'] or n_sta<g['minimum_stations']:
            rows['reason']='event_below_phase_or_station_threshold';removed.append(rows);continue
        event['num_picks']=len(rows);event['num_p_picks']=int(n_p);event['num_s_picks']=int(n_s)
        event['sigma_time']=float(np.sqrt(np.mean(rows.residual**2)))
        if event['sigma_time']>g['max_sigma_time_s']:
            rows['reason']='event_residual_threshold';removed.append(rows);continue
        kept_events.append(event);kept_links.append(rows)
        emit('Gamma event validation',number,len(events))
    rejected=pd.concat(removed,ignore_index=True) if removed else links.iloc[:0].assign(reason='')
    csv_atomic(rejected,out/'gamma_removed_assignments.csv')
    if not kept_events:raise RuntimeError(f'GaMMA events for {date} did not pass configured phase/station thresholds')
    events=pd.DataFrame(kept_events);links=pd.concat(kept_links,ignore_index=True)
    idmap={old:new for new,old in enumerate(events.event_index)};events['idx']=events.event_index.map(idmap)
    events['depth_km']=events.z_km;events['picks']=events.num_picks
    events[['idx','time','latitude','longitude','depth_km','picks']].to_csv(out/'catalog_gamma.csv',index=False)
    links['event_idx']=links.event_index.map(idmap);links['station']=links.station_id;links['phase']=links.phase_type.str.upper()
    links['time']=(links.phase_time-day).dt.total_seconds();links['physical_station']=links.station.map(lambda s:'.'.join(str(s).split('.')[:2]))
    if policy['enabled'] and links.duplicated(['event_idx','physical_station','phase']).any():
        raise ValueError('Output still contains duplicate physical station/phase assignments')
    csv_atomic(links[['event_idx','pick_index','residual','station','phase','time','gamma_score']].rename(columns={'pick_index':'pick_idx'}),out/'assignments_gamma.csv')
    sizes=links.groupby(['event_idx','physical_station','phase']).size()
    atomic_json(out/'gamma_quality_summary.json',dict(version=version('GMMA'),input_picks=len(raw),raw_events=len(catalogs),raw_assignments=len(assignments),events=len(events),assignments=len(links),duplicate_groups=int((sizes>1).sum()),removed_assignments=len(rejected),policy=policy,input_sha256=digest_file(source),score_definition='Original GaMMA mixture density per pick, before output deduplication/refit',time_corrections='Model input only: observed minus station delay and affine S intercept; exported picks retain original arrival times'))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--config',required=True);parser.add_argument('date');args=parser.parse_args()
    process(yaml.safe_load(Path(args.config).read_text()),args.date)

if __name__=='__main__':main()
