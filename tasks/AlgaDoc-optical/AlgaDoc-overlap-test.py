"""AlgaDoc. Multiple dated exports may include the same Sentinel-2 acquisition."""
import importlib
import json
import unittest
from unittest.mock import patch
from pathlib import Path

op=importlib.import_module('AlgaDoc-optical')
first=op.RAW/'ndci/143_2026-12-27'
second=op.RAW/'ndci/143_2026-12-28'

def read(paths):
    issues,hashes=[],{}
    _,desc,frames=op.inputs(143,[op.RAW/'p143',*paths],op.DAY('2026-12-28'),issues,hashes)
    return {r['date']:r for r in desc['days']},desc.get('overlapping_exports',[]),issues,hashes


class TestSnapshots(unittest.TestCase):
    def test_retain_publication(self):
        before,_,a,_=read([first])
        later,_,b,_=read([second])
        actual,repeated,c,hashes=read([first,second])
        self.assertEqual(a+b+c,[])
        self.assertEqual(set(actual),set(before)|set(later))
        self.assertEqual(set(actual)-set(before),{'2026-12-24'})
        self.assertEqual({r['date']for r in repeated},set(before)&set(later))
        self.assertEqual(len(repeated),4)
        self.assertEqual(len(actual),6)
        for p in (first,second):
            self.assertEqual(hashes[op.relative(p)],op.digest(p.read_bytes()))
        for d,value in actual.items():
            expected=(before if d in before else later)[d]
            for key in ('source','scenes','cells','coverage','sd','ndci_median'):
                self.assertEqual(value[key],expected[key])
        for r in repeated:
            self.assertEqual(round(r['alternate_coverage'],7),later[r['date']]['coverage'])
            self.assertEqual(round(r['retained_coverage'],7),before[r['date']]['coverage'])
            self.assertEqual(r['kept'],op.relative(first))
            self.assertEqual(r['alternate'],op.relative(second))

    def test_invalid_inputs_still_fail(self):
        self.assertIn('duplicate_in_one_snapshot',{r['reason']for r in read([first,first])[2]})
        self.assertIn('invalid_snapshot_order',{r['reason']for r in read([second,first])[2]})
        original=Path.read_bytes
        frames=json.loads(original(second))
        frames[0][3]=0
        with patch.object(Path,'read_bytes',lambda p:json.dumps(frames).encode() if p==second else original(p)):
            self.assertIn('coverage_mismatch',{r['reason']for r in read([first,second])[2]})


if __name__=='__main__':unittest.main()
