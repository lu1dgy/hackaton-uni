"""AlgaDoc • CEDA Lakes_cci v3 controlled HTTPServer subset. Cached by exact byte offset."""
import os,sys,time,io,struct,hashlib,datetime as dt,argparse
from pathlib import Path
for var in ('VECLIB_MAXIMUM_THREADS','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[var]='1'
sys.dont_write_bytecode=True
import requests
import h5py
import numpy as np

if not __debug__:
    raise RuntimeError('AlgaDoc checks require assertions enabled.')
CACHE=Path.home()/'.cache/algadoc/parallel/AlgaDoc-cci'
BASE='https://data.cci.ceda.ac.uk/thredds/fileServer/esacci/lakes/data/lake_products/L3S/v3.0/'
OLD_BASE=BASE.replace('v3.0/','v2.1/')
MASK='ESA_CCI_static_lake_mask.nc'
MASK_SHA256='ffa9aed98be8594ccca9b6841420a11f3ee8139d1b733a349250b6c500ebb1d5'
CHL='chla'
UNC='chla_uncertainty'
FLAGS='lwlr_quality_flags'
CHL_TILES=[(10,8),(11,7),(11,8),(10,2),(7,8),(6,4),(10,13),(4,14)]
QA_TILES=[(7,6),(8,5),(7,1),(5,6),(4,3),(7,9),(3,10)]
D22=['20220122','20220209','20220322','20220410','20220519','20220619',
     '20220725','20220813','20220923','20221006','20221110','20221208']
D23=['2023%02d18'%m for m in range(1,13)]
DATES=[days[m-1] for m in (7,1,4,10,12,6,2,9,5,11,3,8) for days in (D22,D23)]
SAMPLE=[d for d in DATES if d in D22 or int(d[4:6]) in (1,4,7,10,12)]
TERMS=['lwlr_cloud','lwlr_land','lwlr_snow_ice','lwlr_bright_pixels','lwlr_land_contaminated',
       'lwlr_atmospheric_correction_failure','lwlr_high_solar_zenith_angle','lwlr_poor_consistency',
       'lwlr_low_consistency','lwlr_floating_cyanobacteria','lwlr_floating_macrophytes_or_mixed_pixel']

def url(d,legacy=False):
    assert d in DATES
    if legacy:
        assert d in D22
    root,version=(OLD_BASE,'2.1.0') if legacy else (BASE,'3.0.0')
    return root+f'merged_product/{d[:4]}/{d[4:6]}/ESACCI-LAKES-L3S-LK_PRODUCTS-MERGED-{d}-fv{version}.nc'

def sha(b):
    return hashlib.sha256(b).hexdigest()

class Fetch:
    def __init__(self, online):
        self.online=online
        self.session=requests.Session()
        self.requests=0
        self.bytes=0
        self.last=0
        self.allocated=sum(p.stat().st_size for p in CACHE.rglob('*') if p.is_file())
    def read(self,address,start=None,end=None):
        if not self.online:
            raise RuntimeError(f'Offline cache incomplete at {address} {start} {end}')
        if not address.startswith((BASE,OLD_BASE)):
            raise ValueError(address)
        if self.allocated>430_000_000 or self.requests>=1500:
            raise RuntimeError('Batch budget reached')
        time.sleep(max(.0,.92-(time.monotonic()-self.last)))
        self.last=time.monotonic()
        self.requests+=1
        headers={'Accept-Encoding':'identity'}
        if start is not None:
            assert 0 <= start < end and end-start<1_000_000
            headers['Range']=f'bytes={start}-{end-1}'
        for i in range(3):
            try:
                reply=self.session.get(address,headers=headers,timeout=(8,35),stream=True,allow_redirects=False)
                break
            except (requests.ConnectionError,requests.Timeout):
                if i==2:
                    raise
                time.sleep(4*(i+1))
                self.requests+=1
        with reply as r:
            if start is not None:
                if r.status_code!=206 or not r.headers.get('Content-Range','').startswith(f'bytes {start}-{end-1}/'):
                    raise IOError(f'Unsupported range response {r.status_code}')
                expected=end-start
            else:
                if r.status_code!=200 or int(r.headers.get('Content-Length','0'))!=6293465:
                    raise IOError(f'Unexpected mask response {r.status_code}')
                expected=6293465
            body=r.raw.read(expected+1)
            if len(body)!=expected:
                raise IOError('Inconsistent byte length')
        self.allocated+=len(body)
        self.bytes+=len(body)
        return body

class Remote(io.RawIOBase):
    """HDF5 reads metadata and selected compressed tiles, no full-file download."""
    def __init__(self,d,fetch,legacy=False):
        self.d=d
        self.url=url(d,legacy)
        self.here=0
        self.dir=CACHE/(('v2-'+d) if legacy else d)
        self.fetch=fetch
        self.blocks={}
        self.checksums={}
        self.used={}
        if fetch.online:
            self.dir.mkdir(exist_ok=True)
        self.total=5000000000
        for p in sorted(self.dir.glob('*.bin')):
            self.blocks[int(p.stem)]=p.read_bytes()
        # Coalesce the opening group, coordinate vectors and nearby HDF5 metadata.
        if fetch.online and not self.blocks:
            self.grab(0,800000)
        head=self.grab(0,64)
        assert head[:8]==b'\x89HDF\r\n\x1a\n' and head[8]==0
        self.total=struct.unpack('<Q',head[40:48])[0]
    def grab(self,start,n):
        end=min(start+n,self.total)
        for a,b in sorted(self.blocks.items()):
            if a<=start and end<=a+len(b):
                if a not in self.checksums:
                    self.checksums[a]=sha(b)
                self.used[a]=self.checksums[a]
                return b[start-a:end-a]
        stop=min(self.total,max(start+4608,end))
        b=self.fetch.read(self.url,start,stop)
        if start in self.blocks:
            assert b.startswith(self.blocks[start])
        (self.dir/f'{start}.bin').write_bytes(b)
        self.blocks[start]=b
        self.used[start]=self.checksums[start]=sha(b)
        return b[:n]
    def readinto(self,b):
        a=self.grab(self.here,len(b))
        b[:len(a)]=a
        self.here+=len(a)
        return len(a)
    def seekable(self):
        return True
    def readable(self):
        return True
    def tell(self):
        return self.here
    def seek(self,pos,whence=0):
        self.here=pos+(self.here if whence==1 else self.total if whence==2 else 0)
        return self.here

def validate(f,d):
    assert f.attrs['time_coverage_start'].decode()==d+'T000000Z'
    assert f.attrs['product_version'].decode()=='v3.0.0'
    assert f[CHL].attrs['units'].decode()=='mg.m-3'
    assert f[UNC].attrs['units'].decode()=='percent'
    assert f[FLAGS].attrs['flag_meanings'].decode().split()==TERMS
    assert np.array_equal(f[FLAGS].attrs['flag_masks'],2**np.arange(11))
    for k in (CHL,UNC,FLAGS):
        assert f[k].shape==(1,21600,43200)
        assert f[k].chunks==((1,1964,3928) if k==FLAGS else (1,1440,2880))
    # Orthogonal coordinates on the 1/120 degree grid. Test the direction explicitly.
    assert abs(float(f['lat'][0])+90-1/240)<1e-5
    assert abs(float(f['lon'][0])+180-1/240)<1e-5

def verify_source(f,d,r):
    # Read both adjacent coordinate vectors together, then check every grid centre.
    lat,lon=f['lat'],f['lon']
    assert lat.id.get_offset()+lat.nbytes==lon.id.get_offset()
    r.grab(lat.id.get_offset(),lat.nbytes+lon.nbytes)
    assert np.max(np.abs(lat[:].astype(float)-(np.arange(21600)+.5)/120+90))<1e-5
    assert np.max(np.abs(lon[:].astype(float)-(np.arange(43200)+.5)/120+180))<1e-5
    assert f.attrs['time_coverage_end'].decode()==d+'T235959Z'
    assert f.attrs['time_coverage_duration'].decode()=='P1D'
    assert int(f['time'][0])==(dt.datetime.strptime(d,'%Y%m%d').date()-dt.date(1970,1,1)).days*86400
    created=f.attrs['date_created'].decode()
    assert dt.date.fromisoformat(created[:10])>=dt.datetime.strptime(d,'%Y%m%d').date()
    assert 'Calimnos' in f.attrs['source'].decode()
    return dict(created=created,tracking_id=f.attrs['tracking_id'].decode(),
                license=f.attrs['license'].decode())

def download(d,fetch):
    r=Remote(d,fetch)
    with h5py.File(r,'r') as f:
        validate(f,d)
        verify_source(f,d,r)
        present={}
        for k in (CHL,UNC,FLAGS):
            ds=f[k]
            h,w=ds.chunks[1:]
            present[k]=0
            for j,i in (QA_TILES if k==FLAGS else CHL_TILES):
                coord=(0,j*h,i*w)
                offset=ds.id.get_chunk_info_by_coord(coord)
                if offset.byte_offset is None:
                    continue
                ds[coord]
                present[k]+=1
    return present

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download',action='store_true',help='Use a single serial connection for missing ranges')
    parser.add_argument('--days',nargs='+',choices=DATES,default=SAMPLE)
    args=parser.parse_args()
    fetch=Fetch(args.download)
    if fetch.online:
        CACHE.mkdir(parents=True,exist_ok=True)
        if not (CACHE/'mask.nc').exists():
            b=fetch.read(BASE+MASK)
            assert sha(b)==MASK_SHA256
            (CACHE/'mask.nc').write_bytes(b)
    assert sha((CACHE/'mask.nc').read_bytes())==MASK_SHA256
    for date in args.days:
        status=download(date,fetch)
        print(date,status,fetch.requests,fetch.bytes,flush=True)
if __name__=='__main__':
    main()
