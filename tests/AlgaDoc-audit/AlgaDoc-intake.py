"""Rebuild the AlgaDoc intake coverage and size exports from the current dated assets."""
import csv
import datetime as dt
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'output/AlgaDoc-intake'
DATA = ROOT/'modules/outlook/data'
ASSETS = ROOT/'design/globe/assets'
OUT.mkdir(parents=True,exist_ok=True)


def read(name, folder=ASSETS):
    path = folder / ('AlgaDoc-' + name + '.json')
    return json.loads(path.read_bytes() if path.exists() else gzip.decompress(path.with_suffix('.json.gz').read_bytes()))


def export(name, header, rows):
    with (OUT / ('AlgaDoc-' + name + '.csv')).open('w',encoding='utf-8-sig',newline='') as target:
        writer = csv.writer(target)
        writer.writerow(header.split())
        for row in rows:
            writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=', '+', '-', '@')) else v for v in row])


def sizes(catalogue):
    for code, record in catalogue.items():
        prefix = [code,record['name'],record['habitat']]
        for name,(lo,hi,kind,source) in record['size'].items():
            yield prefix + [name,lo,hi,kind,record['sources'][source],record.get('size_note')]
        for name,refs in record['size_gaps'].items():
            yield prefix + [name,None,None,'no_data',' | '.join(record['sources'][k] for k in refs),None]


def potential(rows, through, after):
    # Find a possible one-day arrival date. This checks only the sampling calendar.
    calendar = {dt.date.fromisoformat(row[0]).toordinal():row[2] for row in rows}
    for t in sorted({d+k for d in calendar for k in range(1,8)}):
        if t+after>through:
            break
        dates = [d for d in range(t-7,t+after+1) if d in calendar]
        if len({calendar[d] for d in dates})!=1:
            continue
        if sum(d<t for d in dates)<2 or sum(t<d<=t+7 for d in dates)<2:
            continue
        if after==7 or sum(t+7<d for d in dates)>=2:
            return True
    return False


def coverage(atlas, archive):
    assert archive['issued']==atlas['issued']
    thermal = read('aqua-next',DATA)
    simulations = read('modelled-water',DATA)
    context = read('water-context',DATA)
    through = dt.date.fromisoformat(archive['through']).toordinal()
    for key,row in sorted(atlas['catalogue'].items(),key=lambda item:int(item[0])):
        models = simulations.get(key,{}).get('models',{})
        currents = [k for k,v in models.items() if v.get('unit')=='m/s' and v.get('series')]
        temperatures = {v['lead']:v['value'] for v in thermal.get(key,[]) if v['issued']==atlas['issued']}
        analytes = context.get(key,{}).get('chemistry',{}).get('analytes',{})
        sampled = archive['lakes'].get(key,[])
        yield [key,row[0],row[1],atlas['issued'],row[7],row[8],len(sampled),
               sampled[-1][0] if sampled else None,
               int(potential(sampled,through,7)),int(potential(sampled,through,14)),
               temperatures.get(14),temperatures.get(30),' | '.join(currents),
               analytes.get('total_nitrogen',{}).get('end'),analytes.get('total_phosphorus',{}).get('end'),
               atlas.get('plant_sources',{}).get(key,{}).get('matched_raw_filter_pairs')]


def main():
    taxa, atlas, archive = read('taxa'),read('outlook'),read('transit-observations')
    export('sizes','code scientific_name habitats dimension min_um max_um statistic reference_url scope_note',sizes(taxa))
    data = list(coverage(atlas, archive))
    export('intake-coverage',
           'hydrolakes_id name country issued chl_probability_14 chl_probability_30 olci_days olci_last '
           'possible_single_day_arrival_week1 possible_single_day_arrival_both aqua_14_c aqua_30_c '
           'current_model total_n_last total_p_last matched_raw_filter_pairs',data)
    print('Taxon counts', {group:sum(any(k.startswith(group+'_') for k in r['size']) for r in taxa.values())
                             for group in ('cell','colony','filament','chain','bundle')})
    print('lakes',len(data),'OLCI days',sum(row[6] for row in data),'lakes with OLCI',sum(bool(row[6]) for row in data))
    print('Possible one-day calendar matches (week 1, both weeks)',sum(r[8] for r in data),sum(r[9] for r in data))
    print('Aqua +14, +30, local current models',sum(r[10] is not None for r in data),sum(r[11] is not None for r in data),sum(bool(r[12]) for r in data))
    coasts = read('coastal')['sites']
    print('Saved marine surface observations',sum(len(s['rows']) for s in coasts),'/',14*len(coasts))
    for label in ('marine','validation'):
        test = ROOT/'output/AlgaDoc-marine'/('AlgaDoc-'+label+'-test.json')
        if not test.is_file():
            print(label,'test unavailable')
            continue
        metrics = [f for s in json.loads(test.read_bytes())['sites'] if not s['secondary'] for f in s['fits']]
        print(label,len(metrics),'site/leads',sum(f['approved'] for f in metrics),'approved',
              sum(f['test']['n'] for f in metrics),'checked of',sum(f['test']['issued'] for f in metrics))


if __name__=='__main__':
    main()
