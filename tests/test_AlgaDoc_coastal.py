"""Coastal retrieval and quality checks with local fixtures only."""
import datetime as dt
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import h5py
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.outlook import coastal, olci


def scene(day=11, hour=12):
    return dict(id=f'scene-{day}-{hour}', bbox=[9, 9, 11, 11],
                properties=dict(datetime=f'2024-11-{day:02}T{hour:02}:00:00Z'))


def result(item, valid=4):
    return dict(scene=item['id'], date=item['properties']['datetime'][:10],
                values={'coast': [valid, 9, 17., 3., .12, 20., 2., .56]})


class CoastalTest(unittest.TestCase):
    def test_coast_excludes_land_inland_mixed_cloud_and_adjacent_cells(self):
        # Miniature NetCDF-style tile with realistic QA mask and units.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            xy = np.linspace(9.99, 10.01, num=3)
            points = {'coast': [[(x, y) for y in xy for x in xy]]}
            with h5py.File(root / 't_tie-geo-coordinates', 'w') as f:
                f.attrs['ac_subsampling_factor'] = [1]
                for k, values in zip(('longitude', 'latitude'), np.meshgrid(xy, xy)):
                    f.create_dataset(k, data=values).attrs['scale_factor'] = [1.]
            with h5py.File(root / 't_wqsf', 'w') as f:
                ds = f.create_dataset('WQSF', data=np.array([[1, 1, 1], [3, 2, 5], [9, 17, 33]], dtype='uint64'))
                ds.attrs['flag_masks'] = [1, 2, 4, 8, 16, 32, 64, 128]
                ds.attrs['flag_meanings'] = np.bytes_(
                    'WATER INLAND_WATER LAND CLOUD COASTLINE ADJAC INVALID OCNN_FAIL')
            for name, unit in [('CHL_NN', b'lg(re mg.m-3)'), ('TSM_NN', b'lg(re g.m-3)')]:
                path = root / ('t_' + name.lower().replace('_', '-'))
                with h5py.File(path, 'w') as f:
                    ds = f.create_dataset(name, data=np.arange(9).reshape(3, 3))
                    ds.attrs['units'] = np.bytes_(unit)
                    ds.attrs['scale_factor'] = [1.]
                    ds.attrs['add_offset'] = [0.]
                    ds.attrs['_FillValue'] = [-1]
            sampled = olci.inspect_scene(scene(), points, root, marine_only=True)
            self.assertEqual(sampled['values']['coast'][:2], [3, 9])
            self.assertEqual(sampled['values']['coast'][4], 10.)
            ordinary = olci.inspect_scene(scene(), points, root)
            self.assertEqual(ordinary['values']['coast'][:2], [5, 9])
            with h5py.File(root / 't_tsm-nn', 'r+') as f:
                f['TSM_NN'][0, 2] = -1
            self.assertEqual(olci.inspect_scene(scene(), points, root, marine_only=True)['values'], {})

    def test_best_scene_only_per_day_and_medians(self):
        data = [scene(10), scene(11, 11), scene(11, 9)]
        with patch.object(olci, 'catalogue', return_value=data), patch.object(
                olci, 'inspect_scene', side_effect=[result(data[1]), result(data[2], 8), result(data[0])]) as read:
            out = coastal.collect(-44, 152, end='2024-11-11')
        self.assertEqual(out['status'], 'ok')
        self.assertEqual(out['start'], '2024-10-29')
        self.assertEqual((out['scenes_found'], out['scenes_checked']), (3, 3))
        self.assertEqual([row['scene'] for row in out['rows']], ['scene-11-9', 'scene-10-12'])
        self.assertEqual((out['rows'][0]['chl'], out['rows'][0]['tsm']), (.12, .56))
        self.assertTrue(read.call_args.kwargs['marine_only'])
        grid = read.call_args.args[1]['coast'][0]
        self.assertEqual((len(set(grid)), grid[4]), (9, (152, -44)))
        self.assertAlmostEqual((grid[7][0] - 152) * math.cos(math.radians(-44)) * 111320, 400)
        self.assertAlmostEqual((grid[5][1] + 44) * 111320, 400)

    def test_no_data_and_provider_failure_are_distinct(self):
        with patch.object(olci, 'catalogue', return_value=[]) as search:
            self.assertEqual(coastal.collect(0, 180)['reason'], 'dateline')
            search.assert_not_called()
            self.assertEqual(coastal.collect(0, 0)['reason'], 'no_scenes')
            search.return_value = [scene()]
            with patch.object(olci, 'inspect_scene', return_value=dict(values={})):
                out = coastal.collect(10, 10)
                self.assertEqual((out['status'], out['reason']), ('no_data', 'no_usable_pixels'))
            with patch.object(olci, 'inspect_scene', side_effect=TimeoutError()):
                out = coastal.collect(10, 10)
                self.assertEqual((out['status'], out['scenes_checked']), ('unavailable', 0))
            search.return_value = [scene(), scene(10)]
            with patch.object(olci, 'inspect_scene', side_effect=[result(scene()), OSError()]):
                out = coastal.collect(10, 10, end='2024-11-11')
                self.assertEqual((out['status'], len(out['rows'])), ('partial', 1))
            search.return_value = [scene() | {'bbox': [-175, -1, 175, 1]}]
            self.assertEqual(coastal.collect(0, 179.99)['reason'], 'dateline')

    def test_untrusted_params_and_cache_isolation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(olci, 'catalogue', return_value=[]) as search:
            root = Path(temp)
            for query in ('', 'lon=0', 'lat=0&lon=0&day=1', 'lat=0&lat=2&lon=2', 'lon=1&lat=nan',
                          'lon=nan&lat=22', 'lon=0&lat=-85.1', 'lon=181&lat=0', 'lat=0&lon='):
                self.assertEqual(coastal.lookup(query, root)[0], 400, query)
            search.assert_not_called()
            q = 'lat=32.075&lon=34.735'
            out = coastal.lookup(q, root)
            self.assertEqual(out, coastal.lookup(q, root))
            self.assertEqual(search.call_count, 1)
            self.assertEqual(coastal.lookup(q + '1', root)[1]['lon'], 34.7351)
            self.assertEqual(search.call_count, 2)
            for path in root.rglob('*.json'):
                old = time.time() - coastal.CACHE_SECONDS - 2
                os.utime(path, (old, old))
            search.side_effect = OSError()
            self.assertEqual(coastal.lookup(q, root)[0], 503)
            self.assertEqual(coastal.lookup(q, root)[1]['reason'], 'catalogue')
            self.assertEqual(search.call_count, 4)

    def test_deadline_and_no_long_retry(self):
        with patch.object(olci.requests, 'get') as get:
            get.return_value.status_code = 429
            get.return_value.raise_for_status.side_effect = OSError()
            self.assertEqual(coastal.collect(12, 145, limit=30)['status'], 'unavailable')
            self.assertEqual(get.call_count, 1)
        with patch.object(olci, 'catalogue', return_value=[scene()]), patch.object(
                coastal.time, 'monotonic', side_effect=(0, 100)):
            self.assertEqual(coastal.collect(0, 0)['reason'], 'time_limit')
        with self.assertRaises(ValueError):
            coastal.collect(12, 0, end=str(dt.date.today()+dt.timedelta(days=2)))


if __name__ == '__main__':
    unittest.main()
