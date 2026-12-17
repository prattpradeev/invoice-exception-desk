"""Offline checks. Fixture responses exercise validation and persistence only."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from app.__main__ import score_case
from app.desk import process, SCOPES
from app.audit import inspect_invoice


class Desk(unittest.TestCase):
    def test_pack(self):
        plans = set()
        for folder in (Path('../samples'), Path('tests/cases')):
            expected = folder / 'expected' if folder.name == 'samples' else folder.parent / 'expected'
            for path in sorted(folder.glob('*.json')):
                case = json.loads(path.read_text())
                ref = json.loads((expected / path.name).read_text())
                invoice = case['input']['invoice_id']
                facts = inspect_invoice(invoice)
                def fixture(agent, prompt, validate, trace):
                    if agent == 'orchestrator':
                        names = [a for a in SCOPES if a != 'pricing' or facts['evidence']['po_found']]
                        plans.add(tuple(names))
                        answer = dict(agents=names, why='Offline test plan')
                    else:
                        flags = [facts['reason_code'], *facts['other_reasons']]
                        answer = dict(flags=[f for f in flags if f in SCOPES[agent]], finding='Fixture')
                    self.assertFalse(validate({}))
                    self.assertTrue(validate(answer))
                    return answer
                with self.subTest(path=path), TemporaryDirectory() as temp:
                    result = process(case, fixture, Path(temp))
                    self.assertEqual(score_case(result, ref), 1, result)
                    root = Path(temp) / 'mock_system'
                    row = json.loads((root / 'erp_payment_status.jsonl').read_text())
                    self.assertEqual(row['status'], ref['decision'])
                    self.assertEqual((root / 'outbox' / (invoice + '.md')).exists(), ref['decision']=='hold')
        self.assertGreaterEqual(len(plans), 2)

    def test_abort(self):
        with TemporaryDirectory() as temp:
            def unavailable(*args):
                raise RuntimeError('simulated outage')
            with self.assertRaises(RuntimeError):
                process(json.loads(Path('../samples/UC1-S01.json').read_text()), unavailable, Path(temp))
            self.assertFalse((Path(temp)/'mock_system').exists())
