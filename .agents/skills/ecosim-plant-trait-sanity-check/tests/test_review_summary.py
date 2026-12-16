"""Evidence gaps must remain visible without being reported as invalid traits."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_class_information import block, evidence, VALUES
from test_physiological_parameterization import CHECKER
from trait_review_summary import summarize_review


def report(b, findings):
    return CHECKER.build_json(Path('fixture'), [b], [b], findings, 1, 1, None, True)


class ReviewSummaryTests(unittest.TestCase):
    def test_valid_codes_without_evidence_are_not_invalid_inputs(self):
        b = block()
        findings = CHECKER.check_blocks([b], require_class_evidence=True)
        # This fixture supplies class rows only; unrelated missing physiology
        # inputs must not be confused with the class-partition assertion.
        findings = [f for f in findings if f.category in ('class-validation', 'class-evidence')]
        d = report(b, findings)
        r = d['review_summary']
        self.assertEqual(r['class_model_validation']['valid'], 14)
        self.assertEqual(r['class_model_validation']['invalid'], 0)
        self.assertEqual(r['class_evidence_validation']['unresolved'], 14)
        self.assertEqual(r['evidence_gaps']['ERROR'], 1)
        self.assertEqual(r['parameter_screening']['ERROR'], 0)
        # Incomplete validation remains a strict error, not a waiver.
        self.assertGreater(d['finding_counts']['ERROR'], 0)

    def test_invalid_and_missing_class_rows_stay_parameter_errors(self):
        for missing in (False, True):
            b = block()
            p = next(p for p in b.parameters if p.variable == 'IPTYP')
            if missing:
                b.parameters.remove(p)
            else:
                p.raw_value = 'Long day 99'
            findings = CHECKER.check_blocks([b], require_class_evidence=True)
            findings = [f for f in findings if f.category in ('class-validation', 'class-evidence')]
            r = report(b, findings)['review_summary']
            self.assertGreater(r['parameter_screening']['ERROR'], 0)
            self.assertEqual(r['class_model_validation']['invalid'], 1)

    def test_source_backed_contradiction_is_not_a_missing_evidence_gap(self):
        b = block()
        e = evidence(b)
        next(r for r in e['plants'][0]['categorical_expectations']
             if r['variable'] == 'IPTYP')['expected_codes'] = [1]
        r = report(b, CHECKER.check_blocks([b], e, require_class_evidence=True))['review_summary']
        self.assertGreater(r['parameter_screening']['ERROR'], 0)
        self.assertEqual(r['class_evidence_validation']['status'], 'conflicted')
        self.assertEqual(r['evidence_gaps']['ERROR'], 0)

    def test_readback_gap_is_not_an_invalid_code(self):
        b = block()
        p = next(p for p in b.parameters if p.variable == 'INTYP')
        p.raw_value = 'No N-fixation'
        r = report(b, CHECKER.check_blocks([b], require_class_evidence=True))['review_summary']
        self.assertEqual(r['class_model_validation']['unresolved'], 1)
        self.assertEqual(r['class_model_validation']['invalid'], 0)
        self.assertEqual(r['evidence_gaps']['ERROR'], 2)

    def test_complete_class_evidence_does_not_certify_all_trait_literature(self):
        b = block()
        r = report(b, CHECKER.check_blocks([b], evidence(b), require_class_evidence=True))['review_summary']
        self.assertEqual(r['class_evidence_validation']['supported'], 14)
        self.assertEqual(r['class_evidence_validation']['status'], 'supported')
        self.assertEqual(r['literature_review_coverage'], 'requires_separate_evidence_audit')

    def test_strict_physiology_and_user_preference_severities_are_preserved(self):
        b = block()
        findings = [CHECKER.Finding('WARN', b.code, 1, 1, 1, 3,
                                   'VCMX/VOMX/XKCO2/XKO2', 'specificity 200', 'physiology'),
                    CHECKER.Finding('WARN', b.code, 1, 1, 1, 4,
                                   'ANGSH', 'prescribed value', 'user-default')]
        strict = CHECKER.enforce_strict_physiology(findings)
        r = report(b, strict)['review_summary']
        self.assertEqual(r['parameter_screening'], {'ERROR': 1, 'WARN': 1, 'status': 'errors'})
        self.assertEqual(r['evidence_gaps']['ERROR'], 0)

    def test_same_pft_in_different_years_keeps_its_own_readback_status(self):
        plants = []
        findings = []
        for year, status in [(2013, 'unresolved'), (2014, 'invalid')]:
            source = str(year)
            plants.append(dict(source_file=source, pft_code='test41', nz=1, ny=1, nx=1,
                               class_information_validation=[dict(variable='INTYP', model_status=status,
                                                                  evidence_status='unresolved')]))
            findings.append(dict(source_file=source, pft_code='test41', nz=1, ny=1, nx=1,
                                 parameter='INTYP', category='class-validation', severity='ERROR'))
        r = summarize_review(findings, plants)
        self.assertEqual(r['parameter_screening']['ERROR'], 1)
        self.assertEqual(r['evidence_gaps']['ERROR'], 1)

    def test_cli_keeps_strict_failure_and_does_not_modify_description(self):
        text = ('PLANT traits for FUNCTIONAL TYPE (NZ,NY,NX)= 1 1 1 soyb41\n'
                'PLANT CLASS INFORMATION\n' + ''.join(
                    f'{i}| {v}: description:{value}\n' for i, (v, value) in enumerate(VALUES.items(), 1)))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'read_only_fixture.txt'
            p.write_text(text)
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            run = subprocess.run([sys.executable, str(CHECKER.__file__), str(p),
                                  '--strict-physiology', '--require-class-evidence', '--json'],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 1, run.stderr)
            d = json.loads(run.stdout)
            self.assertEqual(d['source_file_sha256'], digest)
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), digest)
            self.assertEqual(len(d['plants'][0]['class_information_validation']), 14)

    def test_rotation_runner_recomputes_summary_instead_of_copying_first_year(self):
        path = Path(__file__).parents[2]/'ameriflux-namelist-generator/scripts/create_site_smoke_run.py'
        spec = importlib.util.spec_from_file_location('trait_summary_smoke', path)
        smoke = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(smoke)
        reports = []
        for year in (2013, 2014):
            b = block()
            b.code = 'maiz41' if year == 2013 else 'soyb41'
            findings = [CHECKER.Finding('ERROR', b.code, 1, 1, 1, 1,
                                      'VCMX', 'fixture', 'physiology')] if year == 2014 else []
            d = report(b, findings)
            d['source_file'] = f'fixture.{year}'
            d['source_file_sha256'] = str(year)
            reports.append(d)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            results = [subprocess.CompletedProcess([], 0, json.dumps(d), '') for d in reports]
            with patch.object(Path, 'glob', return_value=[Path('fixture.2013'), Path('fixture.2014')]), \
                 patch.object(smoke.subprocess, 'run', side_effect=results):
                result = smoke.check_traits(directory, 'SITE', 'case', None)
            self.assertEqual(result['review_summary']['parameter_screening']['ERROR'], 1)
            self.assertEqual(result['review_summary']['class_evidence_validation']['unresolved'], 28)
            combined = json.loads((directory/'SITE_plant_trait_check.json').read_text())
            self.assertEqual(len(combined['source_file_sha256s']), 2)
            self.assertEqual(result['status'], 'errors')

    def test_tracker_correction_flag_cannot_hide_current_strict_errors(self):
        path = Path(__file__).parents[2]/'ecosim-site-run-tracker/scripts/site_run_tracker.py'
        spec = importlib.util.spec_from_file_location('trait_summary_tracker', path)
        tracker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tracker)
        b = block()
        review = report(b, CHECKER.check_blocks([b], require_class_evidence=True))['review_summary']
        traits = dict(errors=3, warnings=2, review_summary=review, web_evidence=None)
        with patch.object(tracker, 'smoke_summary', return_value=dict(
                trait_check=traits, trait_fix_status='fixed')):
            status, detail, _ = tracker.scan_plant_traits(None)
        self.assertEqual(status, 'failed')
        self.assertIn('input/physiology', detail)
        self.assertIn('class evidence incomplete', detail)

    def test_tracker_still_reads_old_reports_without_review_summary(self):
        path = Path(__file__).parents[2]/'ecosim-site-run-tracker/scripts/site_run_tracker.py'
        spec = importlib.util.spec_from_file_location('trait_summary_tracker_old', path)
        tracker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tracker)
        with patch.object(tracker, 'smoke_summary', return_value=dict(
                trait_check=dict(errors=0, warnings=0, web_evidence=None))):
            status, _, _ = tracker.scan_plant_traits(None)
        self.assertEqual(status, 'warning')


if __name__ == '__main__':
    unittest.main()
