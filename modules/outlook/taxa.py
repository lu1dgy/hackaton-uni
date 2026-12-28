"""Public subset of the AlgaDoc operator reference. No site occurrence is inferred."""
import json,math
from urllib.parse import urlsplit
from .archive import DATA
FIELDS=('cell_diameter','cell_width','cell_length','filament_width','filament_length','colony_diameter')
def build():
    root=DATA.parents[2]
    species=json.loads((root/'modules/risk/species.json').read_text())
    out={}
    for r in species:
        code=r['code']
        assert code not in out
        dims={}
        for f in FIELDS:
            lo,hi=r[f+'_min_um'],r[f+'_max_um']
            if lo is not None or hi is not None:
                if lo is not None:assert math.isfinite(lo) and lo>0
                if hi is not None:assert math.isfinite(hi) and hi>0
                if hi is not None and lo is not None:assert lo<=hi
                dims[f]=[lo,hi,r[f+'_status'],r[f+'_source_id']]
        sources={k:u for k,u in r['source_urls'].items()if u and urlsplit(u).scheme in ('https','http') and urlsplit(u).hostname}
        out[code]=dict(name=r['scientific_name'],group=r['group'],habitat=r['water_type_keys'],shape=r['shape_ru'],
            size=dims,rank=r['rank_note'],regional=r['regional_season_evidence_ru'],season_status=r['regional_season_status'],
            analyte=r['analyte_to_check'],filter=r['filter_retention_ru'],evidence=r['filter_evidence'],sources=sources)
    dest=root/'design/globe/assets/AlgaDoc-taxa.json'
    dest.write_text(json.dumps(out,ensure_ascii=False,separators=(',',':'),allow_nan=False))
    print(len(out),'taxa',sum(bool(v['size'])for v in out.values()),'with size information',sum(v['evidence']=='field_case' for v in out.values()),'with filter case reports')
    return len(out)
if __name__=='__main__':build()
