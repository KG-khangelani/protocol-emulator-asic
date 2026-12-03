from itertools import combinations
import unittest

from rank_schedules import evaluate, fit, predict, FEATURES, BUDGET


class SelectionTests(unittest.TestCase):
    def test_cutoff_ties_match_exhaustive_sampling(self):
        labels = {str(i): i for i in range(BUDGET + 2)}
        scores = dict.fromkeys(labels, 0)
        scores["0"] = 1
        possible = [max(labels["0"], *(labels[k] for k in draw))
                    for draw in combinations(list(labels)[1:], BUDGET - 1)]
        result = evaluate(scores, labels)
        peak = max(labels.values())
        self.assertEqual(result["expected_gap_ns"], round(peak - sum(possible) / len(possible), 6))
        self.assertEqual(result["worst_hit_probability"], round(possible.count(peak) / len(possible), 6))
        self.assertEqual(len(set(result["picks"])), BUDGET)
        self.assertIn("0", result["picks"])

    def test_tree_separates_known_step(self):
        samples = [(dict.fromkeys(FEATURES, bit), 100 if bit < 3 else 120) for bit in range(8)]
        tree = fit(samples)
        for features, delay in samples:
            self.assertEqual(predict(tree, features), delay)
