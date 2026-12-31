"""Reproduce the 18-run cache sensitivity experiment. Offline Python 3.9+."""
import csv
from decimal import Decimal as D
from pathlib import Path

RUNS = Path(__file__).parent / 'examples' / 'opencode-runs.csv'
# USD per million uncached input, cache read, generated (including reasoning).
RATES = {'a': (D('0.12'), D('0.0024'), D('0.48')),
         'b': (D('0.07'), D('0.003'), D('0.281'))}
MODELS = {'a': 'opencode/deepseek-v4.1-flash-free', 'b': 'opencode/hy4-flash-free'}
CHECKS = {'allowance': 12, 'billing': 17, 'ledger': 8}


def experiment(rows):
    remaining = {(group + str(i), key) for group in MODELS
                 for key in CHECKS for i in range(1, 4)}
    totals = {key: [0, 0, 0] for key in MODELS}
    for r in rows:
        pair = (r['run'], r['task'])
        if pair not in remaining:
            raise ValueError('Extra or duplicate task')
        remaining.remove(pair)
        group = pair[0][0]
        if (r['model'] != MODELS[group] or r['passed'] != '1'
                or int(r['checks']) != CHECKS[pair[1]] or D(r['observedUSD']) != 0):
            raise ValueError('This replay requires the original accepted, free runs')
        for i, field in enumerate(('uncached', 'cached', 'generated')):
            n = int(r[field])
            if n < 0 or (field == 'generated' and not 0 <= int(r['reasoning']) <= n):
                raise ValueError('Inconsistent token counts')
            totals[group][i] += n
    if remaining:
        raise ValueError('Missing tasks')

    def price(key, keep):
        uncached, cached, generated = totals[key]
        read = keep * cached
        inp, hit, out = RATES[key]
        batch = (uncached + cached - read) * inp + read * hit + generated * out
        return batch * 10000 / 9 / 1000000

    current, hot, cold = price('a', 1), price('b', 1), price('b', 0)
    return current, hot, cold


def read():
    with RUNS.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


if __name__ == '__main__':
    a, b, cold = experiment(read())
    print('18 free runs. Scenarios below are USD per 10,000 accepted tasks.')
    print(f'Baseline {a:.4f} | alternative {b:.4f} | no alternative cache {cold:.4f}')
    print(f'Projected savings: {a-b:+.4f} | cold: {a-cold:+.4f} | one $5 repair: {a-b-5:+.4f}')
    if cold > b and b <= a <= cold:
        print(f'Break-even: keep {(cold-a)/(cold-b):.2%} of measured alternative cache reads.')
