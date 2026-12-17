"""CPU-only regressions for catalogue-gated Share Results v3 and the draft writer."""
import csv
import io
import json
import unittest
from collections import Counter
from unittest.mock import patch
from xml.etree import ElementTree as ET

from test_community_intake import FakeAPI, bundle, core, issue, load, raw_files, writer


VERSION = 'v9.0.0'  # synthetic catalogue entry, never a published release
DRIVER = '620.73.04'


def rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode())))


def v3_files(identity):
    files = raw_files()
    doc = json.loads(files['run.json'])
    doc.update(schema=core.SHARE_V3, units={'native': 'NS', 'vulkan': 'NS'},
               identity=dict(identity, schema=core.SHARE_V3, status='VERIFIED'))
    doc['identity'].pop('share_schema', None)
    doc['gpu'].update(model='NVIDIA GeForce RTX 5060 Ti', pci='10de:2d04', driver=DRIVER)
    doc['run']['clocks'] = {'mode': 'LOCK_REQUESTED', 'core_mhz': 2400, 'memory_mhz': 14001}
    doc['run']['requested'] = list(core.V3_SUITES)
    doc['run']['completed'] = list(core.V3_SUITES)

    count = lambda n: dict(expected=n, completed=n, verified=n, failed=0, held=0, not_run=0, unknown=0)
    process = rows(files['processes.csv'])
    for row in process:
        if row['path'] == 'native':
            row['submission'] = 'RETAINED_SESSION'
    keys = {(row['suite'], row['case'], row['variant'], row['path'], int(row['repeat'])) for row in process}
    q8 = set((suite, case, 'Q8PL', path, repeat) for suite, case, arm, path, repeat in keys if arm == 'D4')
    for suite, case, variant, path, repeat in sorted(q8 | set().union(*(
            core.v3_schedule(suite, set(), True) for suite in core.V3_FRAME_SUITES))):
        process.append(dict(suite=suite, case=case, variant=variant, path=path, repeat=repeat,
                            submission='RETAINED_SESSION' if path == 'native' else 'NOT_RECORDED',
                            completion='CLOSED' if path == 'native' else 'EXECUTED',
                            correctness='BOUNDED_CORRECTNESS_VERIFIED', timing='OK', kernel_records=0,
                            status='VERIFIED'))
    files['processes.csv'] = core.csv_text(process, core.PROCESS_COLUMNS)
    doc['steps'] = [dict(suite=suite, status='COMPLETE',
                         counts=count(sum(row['suite'] == suite for row in process)),
                         clock_check=dict(status='QUALIFIED', relative_rate_range=[0.98, 1.02]))
                    for suite in core.V3_SUITES]
    doc['totals'] = count(len(process))
    files['run.json'] = core.json_bytes(doc)

    for name in list(files):
        if name.endswith('.csv') and '-vulkan-' not in name and name != 'processes.csv':
            # CSV fixtures use the desktop v3 exact-ns headers and code placement.
            records = [{key.replace('_ticks', '_ns'): value for key, value in row.items()}
                       for row in rows(files[name])]
            for row in records:
                row.update(native_code='VRAM_BUFFER', telemetry='BEFORE_AFTER')
                if name == 'samples.csv' and row['case'] == 'parallel-sort':
                    row['work_ns'] = 2610752
            if name == 'test1-d4-processes.csv':
                records.extend([dict(row, arm='Q8PL') for row in records if row['arm'] == 'D4'])
            files[name] = core.csv_text(records, list(records[0]))
    for suite, (prefix, _, _) in core.V3_FRAME_SUITES.items():
        for path in ('native', 'vulkan'):
            native = path == 'native'
            records = []
            for row in process:
                if (row['suite'], row['path']) != (suite, path):
                    continue
                records.append(dict(test=suite, shape=row['case'], arm=row['variant'] if native else 'vulkan',
                    round=row['repeat']-1, process_median_ns='1000000.5' if native else '2345.125',
                    first_ns='1001', warmup_ns='1002', empty_before_ns='16', empty_after_ns='32',
                    clock_mode='LOCK_REQUESTED', telemetry='OFF',
                    **({'native_code': 'VRAM_BUFFER'} if native else {})))
            if records:
                name = prefix + ('-processes.csv' if native else '-vulkan-processes.csv')
                files[name] = core.csv_text(records, list(records[0]))
    return files


class ShareV3Tests(unittest.TestCase):
    def setUp(self):
        trusted = core.catalog()
        self.identity = dict(trusted['v0.1.5'], public_version=VERSION, package_id='v21-r27',
                             share_schema=core.SHARE_V3)
        self.files = v3_files(self.identity)
        self.source = issue(number=1200, gpu='RTX 5060 Ti', version=VERSION)
        self.source['body'] = self.source['body'].replace('620.70.06', DRIVER)
        trusted[VERSION] = self.identity
        self.enterContext(patch.object(core, 'catalog', return_value=trusted))

    def prepared(self):
        return core.prepare(self.source, bundle(self.files))

    def test_reported_data_buffers_survive_rendering_with_independent_placements(self):
        self.files['summary.txt'] = (b'Run: FULL TEST\r\nBuffers: Native VRAM; Vulkan SYSMEM.\r\n'
                                     b'Native code: SYSMEM\r\n\r\nPRIVATE_SUMMARY')
        proposal = self.prepared()
        outputs = core.render(proposal)
        folder = core.record_folder(proposal)
        svg = ET.fromstring(outputs[folder + '/chart.svg'])
        labels = ' '.join(e.text or '' for e in svg.findall('.//{*}text'))
        self.assertIn('Native buffers (reported): VRAM', labels)
        self.assertIn('Vulkan buffers: SYSMEM', labels)
        metadata = json.loads(svg.find('{*}metadata').text)
        self.assertEqual(metadata, json.loads(outputs[folder + '/memory-backing.json']))
        self.assertEqual(metadata['native_dx12']['basis'], 'REPORTED_RUN_SUMMARY')
        self.assertNotIn(b'PRIVATE_SUMMARY', b''.join(outputs.values()))
        proposal['reported_buffers']['native_dx12'] = 'other'
        with self.assertRaisesRegex(core.Refused, 'PROPOSAL_SCHEMA'):
            core.render(proposal)

    def test_ambiguous_or_unrecognized_buffer_lines_are_ignored(self):
        line = b'Buffers: Native VRAM; Vulkan VRAM.'
        for header in (line + b' free text', line + b'\n' + line, b'Native code: VRAM',
                       b'Other text\n\n' + line):
            with self.subTest(header=header):
                self.assertIsNone(core.reported_buffers(b'Run: FULL TEST\n' + header + b'\n\n'))

    def test_benchmark_v3_round_trips_through_real_draft_writer(self):
        proposal = self.prepared()
        self.assertEqual(proposal['state'], 'DATA_READY', proposal['reason'])
        self.assertEqual(proposal['run']['counts']['verified'], 236)
        self.assertEqual(proposal['run']['clocks'], 'lock-requested')
        self.assertEqual({r['unit'] for r in proposal['measurements']}, {'NS'})
        self.assertNotIn('SEPARATE_TIMING_UNITS', proposal['warnings'])
        self.assertEqual(core.validate_proposal(core.load_json(core.json_bytes(proposal))), proposal)
        api = FakeAPI(current=self.source)
        published = writer.publish(proposal, api, 1200)
        self.assertEqual(len(api.prs), 1)
        self.assertTrue(api.prs[0]['draft'])
        data = published['files']
        folder = core.record_folder(proposal)
        self.assertIn(folder + '/chart.svg', data)
        output = core.render(proposal)
        self.assertIn(b'2.61 ms', output[folder + '/chart.svg'])
        self.assertIn(b'2610752', output[folder + '/measurements.csv'])
        ET.fromstring(output[folder + '/chart.svg'])
        self.assertIn(b'Host/GPU clock check: QUALIFIED', output[folder + '/chart.svg'])
        report = load('community_version_report')
        report.core = core
        combined = report.render(VERSION, [proposal])[core.ROOT + VERSION + '-submitted-data.md']
        self.assertIn(b'Q8PL', output[folder + '/d4-chart.svg'])
        for title in (b'FWHT', b'Sponza', b'Neural Grid'):
            self.assertIn(title, combined)

    def test_v3_release_without_catalogue_entry_is_imported_and_legacy_release_refused(self):
        self.assertNotIn('PACKAGE_NOT_CATALOGUED', self.prepared()['warnings'])
        uncatalogued = {key: value for key, value in core.catalog().items() if key != VERSION}
        with patch.object(core, 'catalog', return_value=uncatalogued):
            proposal = self.prepared()
            self.assertEqual((proposal['state'], proposal['reason']), ('DATA_READY', 'OK'))
            self.assertIn('PACKAGE_NOT_CATALOGUED', proposal['warnings'])
            self.assertEqual(core.validate_proposal(core.load_json(core.json_bytes(proposal))), proposal)
            forged = dict(proposal, warnings=[w for w in proposal['warnings'] if w != 'PACKAGE_NOT_CATALOGUED'])
            with self.assertRaisesRegex(core.Refused, '^PROPOSAL_SCHEMA$'):
                core.validate_proposal(forged)
            self.assertIn('/' + VERSION + '/issue-1200', core.record_folder(proposal))
        source = issue(gpu='RTX 5060 Ti', version='v0.1.5')
        self.assertEqual(core.prepare(source, bundle(self.files))['reason'], 'VERSION_MISMATCH')
        run = json.loads(self.files['run.json'])
        run['identity']['public_version'] = 'v0.1.5'
        self.files['run.json'] = core.json_bytes(run)
        self.assertEqual(core.prepare(source, bundle(self.files))['reason'], 'SCHEMA')

    def test_v3_refuses_legacy_units_and_marks_another_build_or_installation(self):
        run = json.loads(self.files['run.json'])
        run['units']['native'] = 'GPU_TICKS'
        self.files['run.json'] = core.json_bytes(run)
        self.assertEqual(self.prepared()['reason'], 'UNITS_MISMATCH')
        run['units']['native'] = 'NS'
        run['identity'].update(manifest_sha256='0' * 64, status='INSTALLED')
        self.files['run.json'] = core.json_bytes(run)
        proposal = self.prepared()
        self.assertEqual((proposal['state'], proposal['reason']), ('DATA_READY', 'OK'))
        self.assertIn('PACKAGE_NOT_CATALOGUED', proposal['warnings'])
        self.assertEqual(core.validate_proposal(core.load_json(core.json_bytes(proposal))), proposal)
        for status in ('UNKNOWN', 'MODIFIED', None):
            run['identity']['status'] = status
            self.files['run.json'] = core.json_bytes(run)
            with self.subTest(status=status):
                self.assertEqual(self.prepared()['reason'], 'IDENTITY_MISMATCH')

    def test_v3_takes_any_driver_version_named_by_both_issue_and_archive(self):
        run = json.loads(self.files['run.json'])
        run['gpu']['driver'] = '580.105.08'
        self.files['run.json'] = core.json_bytes(run)
        self.assertEqual(self.prepared()['reason'], 'DRIVER_MISMATCH')
        self.source['body'] = self.source['body'].replace(DRIVER, '580.105.08, NVIDIA Open kernel module')
        proposal = core.validate_proposal(self.prepared())
        self.assertEqual((proposal['state'], proposal['driver']), ('DATA_READY', '580.105.08'))

    def test_v3_case_added_by_a_later_release_is_imported_and_charted(self):
        def add_case(name, repeats):
            run = json.loads(self.files['run.json'])
            process = rows(self.files['processes.csv'])
            template = next(row for row in process if row['suite'] == 'compute' and row['path'] == 'native')
            process += [dict(template, case=name, repeat=str(r)) for r in repeats]
            samples = rows(self.files['samples.csv'])
            samples += [dict(samples[0], case=name, attempt=str(r)) for r in repeats]
            compute = next(step for step in run['steps'] if step['suite'] == 'compute')
            for counts in (run['totals'], compute['counts']):
                for key in ('expected', 'completed', 'verified'):
                    counts[key] += len(repeats)
            return dict(self.files, **{'run.json': core.json_bytes(run),
                                       'processes.csv': core.csv_text(process, core.PROCESS_COLUMNS),
                                       'samples.csv': core.csv_text(samples, list(samples[0]))})

        source = self.files
        self.files = add_case('parallel-sort4096-24', range(1, 8))
        proposal = self.prepared()
        self.assertEqual((proposal['state'], proposal['reason']), ('DATA_READY', 'OK'))
        self.assertEqual(proposal['run']['counts']['verified'], 243)
        self.assertEqual(core.validate_proposal(core.load_json(core.json_bytes(proposal))), proposal)
        for row in proposal['measurements']:
            if row['suite'] == 'compute' and row['case'] == 'affine' and row['path'] == 'native':
                row['value'] = 270976
        chart = core.render(proposal)[core.record_folder(proposal) + '/chart.svg']
        panels = ET.fromstring(chart).findall('.//{*}rect[@rx="12"]')
        self.assertEqual(len(panels), 4)
        self.assertEqual(len({p.get('y') for p in panels}), 1)
        self.assertIn(b'parallel-sort4096-24', chart)
        labels = ET.fromstring(chart).findall('.//{*}text[@text-anchor="middle"]')
        self.assertIn('270 976 ns', [t.text for t in labels])
        for name in ('exclusive-scan', 'scan-4x8', '4x8-tiled', '256x128', '2x4x8'):
            self.files = add_case(name, range(1, 8))
        proposal = self.prepared()
        compute = next(step for step in proposal['run']['steps'] if step['suite'] == 'compute')
        for clock in ('QUALIFIED', 'NOT_QUALIFIED'):
            with self.subTest(clock=clock):
                compute['reported_clock_qualification'] = clock
                svg = ET.fromstring(core.render(proposal)[core.record_folder(proposal) + '/chart.svg'])
                headings = {t.text for t in svg.findall('.//{*}text[@font-size="22"]')}
                self.assertTrue({'exclusive-scan', 'scan-4x8', '4x8-tiled', '256 × 128', '2 × 4 × 8'} <= headings,
                                headings)
                panels = svg.findall('.//{*}rect[@rx="12"]')
                rows_by_y = Counter(float(p.get('y')) for p in panels)
                self.assertEqual([rows_by_y[y] for y in sorted(rows_by_y)], [4, 4, 1])
                self.assertTrue(all(float(p.get('width')) > 134 for p in panels))
                self.assertLess(max(float(p.get('y')) + float(p.get('height')) for p in panels),
                                float(svg.get('height')))
        for name, repeats in (('parallel-sort4096-24', range(1, 7)), ('Sort 24', range(1, 8)),
                              ('../sort', range(1, 8))):
            self.files = source
            self.files = add_case(name, repeats)
            with self.subTest(name=name, repeats=len(repeats)):
                self.assertEqual(self.prepared()['reason'], 'PROCESS_SCHEDULE')

    def test_new_d4_case_accepts_existing_native_arms_with_all_repeats(self):
        processes = [r for r in rows(self.files['processes.csv']) if r['suite'] == 'd4']
        extra = [dict(r, case='256x256') for r in processes if r['case'] == '128x128' and r['path'] == 'native']

        def parse(added):
            return core.process_rows(core.csv_text(processes + added, core.PROCESS_COLUMNS), ['d4'], core.SHARE_V3)

        parsed = parse(extra)
        self.assertEqual({r['variant'] for r in parsed if r['case'] == '256x256'}, {'B', 'D4', 'Q8PL'})
        for invalid in (extra[:-1], [dict(r, case='BadCase') for r in extra],
                        [dict(r, variant='NEW') for r in extra if r['variant'] == 'B']):
            with self.assertRaisesRegex(core.Refused, '^PROCESS_SCHEDULE$'):
                parse(invalid)

    def test_long_case_headings_fit_middle_and_last_panels(self):
        charts = load('community_charts')
        names = ['affine', 'parallel-scan-large-input-1024', '128 × 128', 'm' * 48]
        groups = [dict(label=name, bars=[]) for name in names]
        svg = ET.fromstring(charts.layout(dict(title='Compute', subtitle='', series=[], groups=groups),
                                          core.format_gpu_duration, {}))
        panels = svg.findall('.//{*}rect[@rx="12"]')
        self.assertEqual(len(panels), 4)
        self.assertEqual(len({p.get('y') for p in panels}), 1)
        headings = svg.findall('.//{*}text[@font-size="22"]')
        axis_titles = [t for t in svg.findall('.//{*}text') if t.text == 'GPU time']
        for name, panel, axis in zip(names, panels, axis_titles, strict=True):
            with self.subTest(name=name):
                x = float(panel.get('x'))
                lines = [t for t in headings if x <= float(t.get('x')) < x + float(panel.get('width'))]
                self.assertEqual(''.join(t.text for t in lines), name)
                # Upper bounds in pixels for these strings in 22 px Liberation Sans Bold.
                glyph_width = 20 if name.startswith('m') else 14
                for line in lines:
                    self.assertLessEqual(float(line.get('x')) + glyph_width * len(line.text),
                                         x + float(panel.get('width')) - 20)
                if len(name) >= 30:
                    self.assertGreater(len(lines), 1)
                else:
                    self.assertEqual(len(lines), 1)
                baselines = [float(t.get('y')) for t in lines]
                self.assertTrue(all(b - a >= 22 for a, b in zip(baselines, baselines[1:])))
                self.assertGreater(float(axis.get('y')) - baselines[-1], 22)

    def test_d4_chart_draws_extra_arms_and_wraps_their_legend(self):
        proposal = self.prepared()
        extra_arms = ('alpha', 'beta', 'delta', 'gamma')
        for key in ('processes', 'measurements'):
            source = [r for r in proposal[key] if r['case'] == '128x128' and r['variant'] == 'B']
            proposal[key].extend(dict(r, variant=arm) for arm in extra_arms for r in source)
        proposal['processes'].sort(key=core.process_key)
        step = next(s for s in proposal['run']['steps'] if s['suite'] == 'd4')
        for counts in (proposal['run']['counts'], step['counts']):
            for key in ('expected', 'completed', 'verified'):
                counts[key] += 7 * len(extra_arms)
        svg = ET.fromstring(core.render(proposal)[core.record_folder(proposal) + '/d4-chart.svg'])
        for arm in extra_arms:
            label = 'Native DX12 · ' + arm
            self.assertIn(label, [t.text for t in svg.findall('.//{*}text')])
            bars = [g.find('{*}path') for g in svg.findall('.//{*}g[{*}title]')
                    if g.find('{*}title').text.startswith(label + ', 128x128:')]
            self.assertEqual(len(bars), 1)
            self.assertRegex(bars[0].get('fill'), '^#[0-9a-fA-F]{6}$')

        charts = load('community_charts')
        swatches = svg.findall('.//{*}rect[@rx="3"]')
        texts = svg.findall('.//{*}text')
        by_row = {}
        for swatch in swatches:
            x, y = float(swatch.get('x')), float(swatch.get('y')) + 12
            label = next(t.text for t in texts if float(t.get('y')) == y and
                         abs(float(t.get('x')) - (x + 28)) < 0.11)
            right = x + 28 + charts.text_width(label, 17)
            by_row.setdefault(y, []).append((x, right, label))
        self.assertEqual([label for row in by_row.values() for _, _, label in row],
                         ['Native DX12 · ' + arm for arm in ('Original', 'D4', 'Q8PL', *extra_arms)] +
                         ['Vulkan NVIDIA'])
        self.assertGreater(len(by_row), 1)
        for row in by_row.values():
            left, right = row[0][0], row[-1][1]
            self.assertGreaterEqual(left, charts.PAD)
            self.assertLessEqual(right, charts.WIDTH - charts.PAD)
            self.assertAlmostEqual(left, charts.WIDTH - right, delta=0.11)
        first_panel = svg.find('.//{*}rect[@rx="12"]')
        self.assertGreater(float(first_panel.get('y')), max(by_row))

    def test_v3_refuses_missing_repeat_and_contradictory_not_run(self):
        process = rows(self.files['processes.csv'])
        self.files['processes.csv'] = core.csv_text(process[:-1], core.PROCESS_COLUMNS)
        self.assertEqual(self.prepared()['reason'], 'PROCESS_SCHEDULE')
        process[0].update(status='NOT_RUN', completion='NOT_RUN')
        self.files['processes.csv'] = core.csv_text(process, core.PROCESS_COLUMNS)
        self.assertEqual(self.prepared()['reason'], 'PROCESS_CONTRADICTION')

    def test_dense_sponza_panels_keep_bars_and_readable_value_labels(self):
        for cases, arms in ((4, 21), (1, 84)):
            with self.subTest(cases=cases, arms=arms):
                proposal = self.prepared()
                for key in ('processes', 'measurements'):
                    template = [r for r in proposal[key] if r['suite'] == 'sponza' and r['variant'] == 'scalar']
                    proposal[key].extend(dict(r, case=f'new-{i}', variant=f'arm-{j}')
                                         for i in range(cases) for j in range(arms) for r in template)
                proposal['processes'].sort(key=core.process_key)
                step = next(s for s in proposal['run']['steps'] if s['suite'] == 'sponza')
                for counts in (step['counts'], proposal['run']['counts']):
                    for key in ('expected', 'completed', 'verified'):
                        counts[key] += cases * arms * 3
                chart = core.render(proposal)[core.record_folder(proposal) + '/sponza-chart.svg']
                svg = ET.fromstring(chart)
                bars = svg.findall('.//{*}g[{*}title]')
                self.assertEqual(len(bars), 2 + cases * arms)
                self.assertTrue(all('median ' in g.find('{*}title').text and g.find('{*}path') is not None
                                    for g in bars))
                labels = [t for t in svg.findall('.//{*}text[@text-anchor="middle"]')
                          if t.text.endswith((' ns', ' ms'))]
                self.assertTrue(all(int(t.get('font-size')) >= 10 for t in labels))
                self.assertEqual(len(labels), len(bars) if arms == 21 else 2)

    def test_v3_does_not_accept_a_vulkan_retained_session(self):
        process = rows(self.files['processes.csv'])
        next(row for row in process if row['path'] == 'vulkan')['submission'] = 'RETAINED_SESSION'
        self.files['processes.csv'] = core.csv_text(process, core.PROCESS_COLUMNS)
        self.assertEqual(self.prepared()['reason'], 'ENUM')

    def test_sponza_only_results_show_the_two_measured_bars(self):
        run = json.loads(self.files['run.json'])
        run['run']['requested'] = run['run']['completed'] = ['sponza']
        run['steps'] = [step for step in run['steps'] if step['suite'] == 'sponza']
        run['totals'] = run['steps'][0]['counts']
        process = [row for row in rows(self.files['processes.csv']) if row['suite'] == 'sponza']
        self.files = {
            'run.json': core.json_bytes(run),
            'processes.csv': core.csv_text(process, core.PROCESS_COLUMNS),
            'test5-sponza-processes.csv': self.files['test5-sponza-processes.csv'],
        }
        self.source['body'] = self.source['body'].replace('Full test completed', 'Selected tests completed')
        proposal = self.prepared()
        self.assertEqual(proposal['state'], 'DATA_READY', proposal['reason'])
        report = load('community_version_report')
        report.core = core
        outputs = report.render(VERSION, [proposal])
        self.assertNotIn(core.record_folder(proposal) + '/chart.svg', outputs)
        index = core.ROOT + proposal['claimed_gpu'] + '/' + VERSION + '/README.md'
        self.assertIn(b'](issue-1200/sponza-chart.svg)', outputs[index])
        self.assertEqual(outputs[index].count(b'!['), 1)
        svg = ET.fromstring(outputs[core.record_folder(proposal) + '/sponza-chart.svg'])
        self.assertEqual(len(svg.findall('.//{*}g/{*}title')), 2)
        self.assertIn('1 ms', ''.join(svg.itertext()))
        self.assertNotIn('Vulkan NVIDIA', ''.join(svg.itertext()))

    def test_unverified_scheduled_q8pl_remains_visible_without_times(self):
        archive = json.loads(self.files['run.json'])
        archive['run']['overall'] = 'PARTIAL'
        archive['run']['completed'].remove('d4')
        d4 = next(step for step in archive['steps'] if step['suite'] == 'd4')
        d4['status'] = 'PARTIAL'
        processes = rows(self.files['processes.csv'])
        failed = [row for row in processes if row['variant'] == 'Q8PL']
        for row in failed:
            row.update(status='FAIL', correctness='FAILED', timing='NOT_RECORDED')
        for counts in (archive['totals'], d4['counts']):
            counts['verified'] -= len(failed)
            counts['failed'] += len(failed)
        name = 'test1-d4-processes.csv'
        measurements = [row for row in rows(self.files[name]) if row['arm'] != 'Q8PL']
        self.files[name] = core.csv_text(measurements, measurements[0])
        self.files['run.json'] = core.json_bytes(archive)
        self.files['processes.csv'] = core.csv_text(processes, core.PROCESS_COLUMNS)
        proposal = self.prepared()
        self.assertEqual(proposal['state'], 'DATA_READY', proposal['reason'])
        report = load('community_version_report')
        report.core = core
        output = report.render(VERSION, [proposal])
        svg = ET.fromstring(output[core.record_folder(proposal) + '/d4-chart.svg'])
        self.assertEqual(len(svg.findall('.//{*}g/{*}title')), 9)
        self.assertEqual(len(svg.findall('.//{*}rect[@rx="12"]')), 3)
        self.assertIn('Reported run status: PARTIAL', ' '.join(svg.itertext()))
        self.assertIn('Do not infer a speedup', ' '.join(svg.itertext()))
        self.assertEqual(sum(t.text == 'not measured' for t in svg.findall('.//{*}text')), 3)
        self.assertIn('Q8PL', ''.join(svg.itertext()))


if __name__ == '__main__':
    unittest.main()
