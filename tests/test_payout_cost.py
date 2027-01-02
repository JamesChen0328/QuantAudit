import copy
import functools
import json
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quantaudit import payout_cost as pc

from quantaudit.parsers import load_trades

from quantaudit.propfirm import simulate_prop_firm_days

def preset(amount=150, billing="one-off", currency="USD", **extra):
    return {
        "key": "test",
        "label": "Test preset",
        "challenge_fee": {"amount": amount, "currency": currency, "billing": billing},
        **extra,
    }

def simulation(n=1000, passed=500, payout=250):
    return {
        "preset": "test",
        "n_sims": n,
        "pass_count": passed,
        "pass_prob_pct": round(passed / n * 100, 2),
        "unresolved_pct": 20.0,
        "payout": {
            "first_payout_count": payout,
            "first_payout_prob_pct": round(payout / n * 100, 2),
            "first_payout_given_pass_pct": round(payout / passed * 100, 2) if passed else None,
            "funded_unresolved_pct": 5.0,
            "rules": {"calendar_days_per_trading_day": 1.0},
        },
    }

def codes(result):
    return {r["code"] for r in result["unavailable_reasons"]}

def monthly_durations():
    return [
        {"outcome": "failure", "activated": False, "subscription_days": 60, "count": 50},
        {"outcome": "failure", "activated": True, "subscription_days": 31, "count": 25},
        {"outcome": "success", "activated": True, "subscription_days": 30, "count": 25},
    ]

@functools.lru_cache(maxsize=None)
def get_sample():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    return load_trades(root / "samples" / "overfit_scalper_120.csv")


class PayoutCostTests(unittest.TestCase):
    def test_full_fee_assumed_for_missing_reset_and_unresolved_disclosed(self):
        p, s = (preset(), simulation())
        before = copy.deepcopy((p, s))
        r = pc.estimate_payout_cost(p, s)
        self.assertTrue(r['available'])
        self.assertEqual(r['payout_probability'], 0.25)
        self.assertEqual(r['expected_attempts'], 4)
        self.assertEqual(r['expected_fees'], 600)
        self.assertEqual(r['breakdown'], {'initial_fee': 150, 'retry_fees': 450, 'activation_fees': 0, 'monthly_fees': 0})
        self.assertEqual(r['fees']['retry_fee_source'], 'assumed_full_fee')
        self.assertEqual((r['median_attempts'], r['median_fees']), (3, 450))
        self.assertEqual((r['p90_attempts'], r['p90_fees']), (9, 1350))
        self.assertEqual(r['unresolved'], {'evaluation': 0.2, 'funded': 0.05, 'total': 0.25})
        self.assertIn(pc.INDEPENDENCE, r['assumptions'])
        self.assertIn(pc.UNRESOLVED, r['assumptions'])
        self.assertTrue(any(('No reset fee is recorded' in a for a in r['assumptions'])))
        self.assertTrue(any(('25.00%' in a for a in r['assumptions'])))
        self.assertEqual((p, s), before)
        json.dumps(r, allow_nan=False)

    def test_reset_only_after_failed_evaluation(self):
        p = preset(reset_fee={'amount': 70, 'currency': 'USD'}, activation_fee={'amount': 139, 'currency': 'USD'})
        r = pc.estimate_payout_cost(p, simulation())
        self.assertEqual(r['breakdown']['retry_fees'], 2 * 70 + 150)
        self.assertEqual(r['breakdown']['activation_fees'], 278)
        self.assertEqual(r['expected_fees'], 150 + 290 + 278)
        self.assertEqual(r['quantile_method'], 'dynamic_programming')
        p['reset_fee'] = 0
        self.assertEqual(pc.estimate_payout_cost(p, simulation())['breakdown']['retry_fees'], 150)
        override = pc.estimate_payout_cost(p, simulation(), reset_fee=100, activation_fee=0)
        self.assertEqual(override['expected_fees'], 150 + 200 + 150)

    def test_matches_repeated_attempts_guide_when_every_pass_pays(self):
        s = simulation(n=10000, passed=6671, payout=6671)
        r = pc.estimate_payout_cost(preset(activation_fee=139), s)
        self.assertAlmostEqual(r['expected_fees'], 150 / 0.6671 + 139, delta=0.01)
        self.assertEqual(r['breakdown']['activation_fees'], 139)

    def test_certain_payout_and_currency(self):
        p = preset(477, currency='EUR')
        r = pc.estimate_payout_cost(p, simulation(passed=1000, payout=1000))
        self.assertEqual(r['currency'], 'EUR')
        self.assertTrue(r['expected_fees'] == r['median_fees'] == r['p90_fees'] == 477)
        self.assertEqual(r['median_attempts'], 1)
        self.assertEqual(r['summary'], 'Estimated average fees before the first payout: EUR 477.00. Estimates use regular prices before discounts and refunds.')

    def test_unavailable(self):
        for p, s, code in [(preset(challenge_fee=None), simulation(), 'missing_fee'), (preset(-1), simulation(), 'invalid_fee'), (preset(float('nan')), simulation(), 'invalid_fee'), (preset(True), simulation(), 'invalid_fee'), (preset(billing='weekly'), simulation(), 'invalid_fee'), (preset(reset_fee=-5), simulation(), 'invalid_fee'), (preset(reset_fee={'amount': 10, 'currency': 'EUR'}), simulation(), 'currency_mismatch'), (preset(), None, 'missing_payout'), (preset(), {'error': 'No trades supplied'}, 'simulation_error'), (preset(), {'n_sims': 100, 'payout': None}, 'missing_payout'), (preset(), {'n_sims': 100, 'payout': {'available': False}}, 'missing_payout'), (preset(), simulation(payout=0), 'payout_probability_zero'), (preset(), simulation(n=100000, passed=100, payout=5), 'payout_probability_zero'), (preset(), simulation(passed=100, payout=200), 'invalid_simulation'), (preset(billing='monthly'), simulation(), 'missing_duration'), ('unknown_preset_key', simulation(), 'unknown_preset')]:
            with self.subTest(p=p, s=s, code=code):
                r = pc.estimate_payout_cost(p, s)
                self.assertFalse(r['available'])
                self.assertIn(code, codes(r))
                self.assertIsNone(r['expected_fees'])
                self.assertIsNone(r['median_fees'])
                self.assertIsNone(r['p90_fees'])
                self.assertTrue(r['summary'].startswith('Unavailable: '))
                json.dumps(r, allow_nan=False)

    def test_exact_counts_and_percentage_fallback(self):
        s = simulation(n=100000, passed=20, payout=10)
        s['payout']['first_payout_prob_pct'] = 0.0
        self.assertEqual(pc.estimate_payout_cost(preset(), s)['payout_probability'], 0.0001)
        s = simulation()
        del s['payout']['first_payout_count']
        del s['pass_count']
        self.assertEqual(pc.estimate_payout_cost(preset(), s)['expected_fees'], 600)
        s['preset'] = 'another'
        self.assertIn('preset_mismatch', codes(pc.estimate_payout_cost(preset(), s)))

    def test_notes_are_not_used_to_calculate_fees(self):
        p = preset(not_modelled=[{'status': 'not_modelled', 'scope': 'funded', 'text': 'The $99 activation fee is not included.'}], notes='The activation fee is $20.')
        r = pc.estimate_payout_cost(p, simulation())
        self.assertTrue(r['available'])
        self.assertEqual(r['fees']['activation_fee_source'], 'not_recorded')
        p['activation_fee'] = {'amount': 10, 'currency': 'USD'}
        self.assertEqual(pc.estimate_payout_cost(p, simulation())['fees']['activation_fee'], 10)
        p['activation_timing'] = 'invalid'
        self.assertIn('invalid_fee', codes(pc.estimate_payout_cost(p, simulation())))

    def test_monthly_billing(self):
        self.assertEqual([pc.billing_periods(d, 1.0) for d in (1, 30, 31, 60, 61)], [1, 1, 2, 2, 3])
        p = preset(50, billing='monthly', reset_fee=40, activation_fee=20)
        s = simulation(n=100, passed=50, payout=25)
        r = pc.estimate_payout_cost(p, s, durations=monthly_durations())
        self.assertTrue(r['available'])
        self.assertEqual(r['breakdown'], {'initial_fee': 50.0, 'retry_fees': 130.0, 'activation_fees': 40.0, 'monthly_fees': 150.0})
        self.assertEqual(r['expected_fees'], 370.0)
        bad = monthly_durations()
        bad[0]['count'] -= 1
        self.assertIn('invalid_duration', codes(pc.estimate_payout_cost(p, s, durations=bad)))

    def test_variable_percentiles_agree_with_monte_carlo(self):
        p = preset(50, billing='monthly', reset_fee=40, activation_fee=20)
        s = simulation(n=100, passed=50, payout=25)
        r = pc.estimate_payout_cost(p, s, durations=monthly_durations())
        rng = np.random.default_rng(123)
        totals = np.full(20000, 50.0)
        active = np.arange(len(totals))
        extras = np.array([50.0, 70.0, 20.0])
        while len(active):
            draw = rng.choice(3, size=len(active), p=[0.5, 0.25, 0.25])
            totals[active] += extras[draw]
            active = active[draw != 2]
            totals[active] += np.where(draw[draw != 2] == 0, 40.0, 50.0)
        totals.sort()
        self.assertAlmostEqual(totals.mean(), r['expected_fees'], delta=max(abs(r['expected_fees']) * 0.02, 1e-12))
        from collections import defaultdict
        active_dist = {50.0: 1.0}
        done = defaultdict(float)
        for _ in range(150):
            nxt = defaultdict(float)
            for cost, mass in active_dist.items():
                nxt[cost + 50 + 40] += mass * 0.5
                nxt[cost + 70 + 50] += mass * 0.25
                done[cost + 20] += mass * 0.25
            active_dist = nxt
        exact = []
        for q in (0.5, 0.9):
            cumulative = 0.0
            for cost in sorted(done):
                cumulative += done[cost]
                if cumulative + 1e-12 >= q:
                    exact.append(cost)
                    break
        self.assertEqual([r['median_fees'], r['p90_fees']], exact)
        for q, value in ((0.5, r['median_fees']), (0.9, r['p90_fees'])):
            self.assertLessEqual(np.mean(totals < value), q + 0.015)
            self.assertGreaterEqual(np.mean(totals <= value), q - 0.015)

    def test_monthly_simulation_preserves_joint_outcomes(self):
        sample = get_sample()
        trades, cash = sample
        key = 'topstep_combine_50k'
        sim = simulate_prop_firm_days(trades, starting_cash=cash, preset=key, n_sims=300, seed=7)
        rows = pc._collect_durations(trades, cash, key, sim, False, True, 0.0)
        self.assertEqual(sum((x['count'] for x in rows)), 300)
        self.assertEqual(sum((x['count'] for x in rows if x['outcome'] == 'success')), sim['payout']['first_payout_count'])
        self.assertEqual(sum((x['count'] for x in rows if x['activated'])), sim['pass_count'])
        rules = pc.pf.PROP_FIRM_PRESETS[key]
        days, _ = pc.pf._days_with_trades(trades)
        days = [[v * float(rules['account_size']) / cash for v in d] for d in days]
        draws = np.random.default_rng(7).integers(0, len(days), size=(300, int(rules['max_days'])))
        outcomes, _ = pc.pf._simulate_evaluation(days, draws, dict(rules), float(rules['account_size']), 0.0)
        states, replay = pc._funded_states(days, outcomes, dict(rules), float(rules['account_size']), 0.0, trades, 7)
        self.assertEqual(replay, sim['payout'])
        self.assertEqual(sum((v == 'payout' for v in states.values())), sim['payout']['first_payout_count'])
        expected = pc.estimate_payout_cost(key, sim, durations=rows)
        actual = pc.simulate_payout_cost(trades, starting_cash=cash, preset=key, n_sims=300, seed=7)
        self.assertEqual(actual, expected)
        self.assertTrue(actual['available'])

    def test_blusky_launch_fee_uses_first_phase(self):
        sample = get_sample()
        trades, cash = sample
        key = 'blusky_launch_50k'
        sim = simulate_prop_firm_days(trades, starting_cash=cash, preset=key, n_sims=300, seed=42)
        r = pc.simulate_payout_cost(trades, starting_cash=cash, preset=key, n_sims=300, seed=42)
        self.assertTrue(r['available'])
        self.assertEqual(r['fees']['activation_timing'], 'first_evaluation_phase')
        self.assertEqual(r['activation_probability'], sim['phases'][0]['pass_count'] / 300)
        self.assertAlmostEqual(r['breakdown']['activation_fees'], 99 * sim['phases'][0]['pass_count'] / sim['payout']['first_payout_count'], delta=0.01)

    def test_compare_presets(self):
        sample = get_sample()
        trades, cash = sample
        keys = ['earn2trade_tcp_25k', 'bulenox_qual_50k', 'unknown_preset_key']
        r = pc.compare_payout_costs(trades, starting_cash=cash, presets=keys, n_sims=200)
        self.assertEqual(list(r), keys)
        self.assertEqual(r['earn2trade_tcp_25k']['fees']['activation_fee'], 139)
        self.assertIn('missing_payout', codes(r['bulenox_qual_50k']))
        self.assertIn('unknown_preset', codes(r['unknown_preset_key']))
        empty = pc.simulate_payout_cost([], preset='earn2trade_tcp_25k', n_sims=10)
        self.assertIn('simulation_error', codes(empty))

    def test_included_free_retry(self):
        p = preset(100, reset_fee=60, activation_fee=10, free_retry={'count': 1, 'type': 'included'})
        s = simulation()
        r = pc.estimate_payout_cost(p, s)
        self.assertTrue(r['available'])
        rng = np.random.default_rng(9)
        n = 20000
        totals = np.full(n, 100.0)
        free = np.zeros(n, dtype=bool)
        active = np.arange(n)
        while len(active):
            draw = rng.choice(3, size=len(active), p=[0.5, 0.25, 0.25])
            totals[active] += np.where(draw != 0, 10.0, 0.0)
            next_free = (draw == 0) & ~free[active]
            charge = np.where(next_free, 0.0, np.where(draw == 0, 60.0, 100.0))
            keep = draw != 2
            totals[active[keep]] += charge[keep]
            free[active[keep]] = next_free[keep]
            active = active[keep]
        cycles = 4 / 1.5
        retry_cost = cycles * (0.5 * 0.5 * 60 + 1.5 * 0.25 * 100)
        self.assertAlmostEqual(r['expected_fees'], 100 + retry_cost + 20, delta=0.01)
        self.assertAlmostEqual(totals.mean(), r['expected_fees'], delta=max(abs(r['expected_fees']) * 0.025, 1e-12))
        for q, value in ((0.5, r['median_fees']), (0.9, r['p90_fees'])):
            self.assertIsNotNone(value)
            self.assertLessEqual(np.mean(totals < value), q + 0.015)
            self.assertGreaterEqual(np.mean(totals <= value), q - 0.015)
        conditional = preset(100, free_retry={'count': None, 'type': 'conditional'})
        c = pc.estimate_payout_cost(conditional, simulation())
        self.assertEqual(c['expected_fees'], 400)
        self.assertTrue(any(('Conditional free retries' in x for x in c['assumptions'])))
        bad = preset(free_retry={'count': 0, 'type': 'included'})
        self.assertIn('invalid_free_retry', codes(pc.estimate_payout_cost(bad, simulation())))

    def test_stored_addendum_and_structured_fees(self):
        from quantaudit.import_presets import validate_preset
        from quantaudit.propfirm import get_prop_preset_fees
        root = Path(__file__).resolve().parents[1]
        store = json.loads((root / 'quantaudit/data/prop_presets.json').read_text())['presets']
        addendum = {}
        addendum.update({})
        for key, entry in addendum.items():
            self.assertEqual(store[key]['challenge_fee'], entry['challenge_fee'])
            for field in ('reset_fee', 'activation_fee'):
                actual = store[key].get(field)
                expected = entry[field]
                if expected is None:
                    self.assertIsNone(actual)
                else:
                    self.assertEqual({k: actual[k] for k in ('amount', 'currency')}, expected)
        self.assertEqual(store['ftmo_2step_phase1']['challenge_fee']['currency'], 'EUR')
        ftmo_sim = simulation()
        ftmo_sim['preset'] = 'ftmo_2step_phase1'
        ftmo = pc.estimate_payout_cost(store['ftmo_2step_phase1'], ftmo_sim)
        self.assertEqual(ftmo['currency'], 'EUR')
        self.assertEqual(ftmo['expected_fees'], 540 * 4)
        self.assertIn('regular prices before discounts and refunds', ftmo['summary'])
        self.assertTrue(any('regular prices before discounts and refunds' in x for x in ftmo['assumptions']))
        self.assertEqual(store['apex_eod_50k']['challenge_fee']['amount'], 202.7)
        self.assertEqual(store['apex_eod_50k']['activation_fee']['amount'], 79)
        self.assertEqual(store['fundedelite_2step_free_retry_100k']['challenge_fee']['amount'], 519)
        earn = get_prop_preset_fees('earn2trade_tcp_25k')
        self.assertEqual(earn['reset_fee']['amount'], 70)
        self.assertEqual(earn['activation_fee']['amount'], 139)
        earn['reset_fee']['amount'] = 1
        self.assertEqual(get_prop_preset_fees('earn2trade_tcp_25k')['reset_fee']['amount'], 70)
        self.assertEqual(get_prop_preset_fees('blusky_launch_50k')['activation_timing'], 'first_evaluation_phase')
        self.assertEqual(get_prop_preset_fees('fundedelite_2step_free_retry_100k')['free_retry']['count'], 1)
        base = copy.deepcopy(store['earn2trade_tcp_25k'])
        self.assertEqual(validate_preset(base['key'], base), [])
        invalid = [('reset_fee', {'amount': -1, 'currency': 'USD'}), ('reset_fee', {'amount': 10, 'currency': 'EUR'}), ('activation_fee', 10), ('activation_fee', {'amount': True, 'currency': 'USD'}), ('activation_timing', 'funded'), ('free_retry', {'count': None, 'type': 'included'})]
        for field, value in invalid:
            item = copy.deepcopy(base)
            item[field] = value
            self.assertTrue(validate_preset(item['key'], item), (field, value))

    def test_comparison_groups_currencies(self):
        eur = pc.estimate_payout_cost(preset(100, currency='EUR'), simulation())
        usd = pc.estimate_payout_cost(preset(200, currency='USD'), simulation())
        usd2 = pc.estimate_payout_cost(preset(50, currency='USD'), simulation())
        missing = pc.estimate_payout_cost(preset(challenge_fee=None), simulation())
        grouped = pc.group_payout_costs_by_currency({'eur': eur, 'usd': usd, 'usd2': usd2, 'missing': missing})
        self.assertEqual(grouped, {'by_currency': {'EUR': ['eur'], 'USD': ['usd2', 'usd']}, 'unavailable': ['missing']})


if __name__ == "__main__":
    unittest.main()
