"""Build a portable 1.0 source archive with available assets and an integrity manifest."""
from pathlib import Path
import argparse,hashlib,io,json,tarfile


def build(destination):
    from pyquakeloc import __version__
    from pyquakeloc.contracts import digest_file
    root = Path(__file__).resolve().parent.parent
    destination = Path(destination).resolve();destination.mkdir(parents=True,exist_ok=True)
    protected = json.loads((root/'pyquakeloc/numerical_files.sha256.json').read_text())
    for name,expected in protected.items():
        if digest_file(root/'pyquakeloc/engines'/name)!=expected:
            raise ValueError(f'Numerical engine changed: {name}')
    allowed=json.loads((root/'source_files.sha256.json').read_text())
    selected=[root/name for name in allowed]+[root/'source_files.sha256.json']
    for p in selected:
        if p.is_symlink() or not p.resolve().is_relative_to(root):
            raise ValueError(f'Unexpected release input: {p}')
        if p.name!='source_files.sha256.json' and digest_file(p)!=allowed[str(p.relative_to(root))]:
            raise ValueError(f'Release input changed: {p}')
    manifest={str(p.relative_to(root)):digest_file(p) for p in sorted(selected)}
    prefix=f'pyquakeloc-{__version__}'
    path=destination/f'{prefix}.tar.gz'
    with tarfile.open(path,'w:gz',compresslevel=1) as archive:
        for p in sorted(selected):archive.add(p,arcname=f'{prefix}/{p.relative_to(root)}',recursive=False)
        for name,content in [('release_files.sha256.json',json.dumps(manifest,indent=2)+'\n'),]:
            data=content.encode();info=tarfile.TarInfo(f'{prefix}/{name}');info.size=len(data);info.mode=0o644;archive.addfile(info,io.BytesIO(data))
    checksum=digest_file(path)
    path.with_suffix('.gz.sha256').write_text(f'{checksum}  {path.name}\n')
    print(json.dumps({'archive':str(path),'sha256':checksum,'files':len(selected),'bytes':path.stat().st_size},indent=2))
    return path


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default=str(Path(__file__).resolve().parents[2]/'dist'))
    build(parser.parse_args().output)
