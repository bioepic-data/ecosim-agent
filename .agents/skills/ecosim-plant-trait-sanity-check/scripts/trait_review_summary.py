"""Separate parameter findings from unresolved validation evidence without waivers."""


def partition_findings(findings, plants):
    """Keep invalid inputs and evidence contradictions outside the coverage bucket."""
    records = {
        (p.get('source_file'), p['pft_code'], p['nz'], p['ny'], p['nx'], r['variable']): r
        for p in plants for r in p.get('class_information_validation', [])
    }
    groups = {'parameter_screening': [], 'evidence_gaps': []}
    for finding in findings:
        key = tuple(finding.get(k) for k in ('source_file', 'pft_code', 'nz', 'ny', 'nx', 'parameter'))
        record = records.get(key, {})
        gap = (
            finding.get('category') == 'class-evidence'
            and finding.get('parameter') == 'PLANT CLASS INFORMATION'
        ) or (
            finding.get('category') == 'class-validation'
            and record.get('model_status') == 'unresolved'
        )
        groups['evidence_gaps' if gap else 'parameter_screening'].append(finding)
    return groups


def summarize_review(findings, plants):
    """Preserve strict severities while reporting class encoding and evidence apart."""
    groups = partition_findings(findings, plants)
    counts = {
        group: {s: sum(f.get('severity') == s for f in rows) for s in ('ERROR', 'WARN')}
        for group, rows in groups.items()
    }
    parameter = counts['parameter_screening']
    parameter['status'] = 'errors' if parameter['ERROR'] else ('warnings' if parameter['WARN'] else 'passed')
    records = [r for p in plants for r in p.get('class_information_validation', [])]
    model = {s: sum(r.get('model_status') == s for r in records) for s in ('valid', 'invalid', 'unresolved')}
    evidence = {s: sum(r.get('evidence_status') == s for r in records) for s in ('supported', 'contradicted', 'unresolved')}
    model['status'] = ('invalid' if model['invalid'] else 'unresolved' if model['unresolved'] else
                       'valid' if records and model['valid'] == len(records) else 'not_assessed')
    evidence['status'] = ('conflicted' if evidence['contradicted'] else
                          'supported' if records and evidence['supported'] == len(records) else
                          'incomplete' if records else 'not_assessed')
    return {
        **counts,
        'class_model_validation': model,
        'class_evidence_validation': evidence,
        'literature_review_coverage': 'requires_separate_evidence_audit',
    }


def review_summary_lines(summary):
    """Render the same distinct verdicts for single-year and rotation reports."""
    p = summary['parameter_screening']
    g = summary['evidence_gaps']
    m = summary['class_model_validation']
    e = summary['class_evidence_validation']
    return [
        f"Input/physiology screening: {p['status']} ({p['ERROR']} ERROR, {p['WARN']} WARN)",
        f"Evidence-gap findings: {g['ERROR']} ERROR, {g['WARN']} WARN (strict requirements retained)",
        f"Class encoding/readback: {m['status']} ({m['valid']} valid, {m['invalid']} invalid, {m['unresolved']} unresolved items)",
        f"Class ecological evidence: {e['status']} ({e['supported']} supported, {e['contradicted']} contradicted, {e['unresolved']} unresolved items)",
        'Literature-review coverage: requires a separate evidence audit; a passing screen is not ecological validation.',
    ]
