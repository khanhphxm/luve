#!/usr/bin/env python3
"""Tests what moves.py takes for a difference."""
import unittest

from moves import differences, leads_alike

MOVES = [('a/init.luau', 'a.luau')]
BROKEN = "a/init.luau:3:9 error[unknown-require] In an init file, './' starts beside its folder, not in it."
OTHER = 'a/init.luau:5:1 error[type-mismatch] Expected a number.'


class Differences(unittest.TestCase):
    def test_a_require_that_was_broken_before_is_no_difference(self):
        self.assertEqual(differences([BROKEN, OTHER], [OTHER.replace('a/init', 'a')], MOVES, set()), ([], []))
        missing = 'a.luau:3:9 error[unknown-require] No module exists at this path.'
        self.assertEqual(differences([BROKEN], [missing], MOVES, set()), ([], []))

    def test_a_require_that_breaks_is_one(self):
        missing = 'a.luau:4:9 error[unknown-require] No module exists at this path.'
        worse, better = differences([BROKEN], [missing], MOVES, set())
        self.assertEqual((worse, better), (['a/init.luau:4:9 error[unknown-require] No module exists at this path.'], []))

    def test_any_other_problem_that_goes_is_one(self):
        self.assertEqual(differences([BROKEN, OTHER], [], MOVES, set()), ([], [OTHER]))


class LeadsAlike(unittest.TestCase):
    OLD, NEW = b'local x = 1\nlocal m = require(top.m)\n', b'local x = 1\nlocal m = require(script.Parent.m)\n'

    def lead(self, answers, old=OLD, new=NEW):
        return leads_alike(old, new, lambda text, line, column: answers.get(text.split(b'\n')[line][:column + 1]))

    def test_another_path_to_the_same_module(self):
        self.assertTrue(self.lead({b'local m = require(top.m': 'm', b'local m = require(script.Parent.m': 'm'}))

    def test_a_path_to_another_module_or_to_none_any_more(self):
        self.assertFalse(self.lead({b'local m = require(top.m': 'm', b'local m = require(script.Parent.m': 'n'}))
        self.assertFalse(self.lead({b'local m = require(top.m': 'm'}))

    def test_a_path_that_led_nowhere(self):
        self.assertTrue(self.lead({b'local m = require(script.Parent.m': 'm'}))

    def test_a_change_beside_the_path(self):
        self.assertFalse(leads_alike(self.OLD, self.OLD.replace(b'x = 1', b'x = 2'), lambda *_: 'm'))
        self.assertFalse(leads_alike(self.OLD, self.OLD + b'\n', lambda *_: 'm'))


if __name__ == '__main__':
    unittest.main()
