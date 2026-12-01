#! /usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import json
import os
import subprocess
import sys
import timeit
from dataclasses import dataclass
from typing import Optional

from itertools import product
from pathlib import Path

"""
This test component checks that plans found in several different domains
and configurations have the expected optimal cost, and optionally tracks
performance metrics (wall time, peak memory) per test.

The expected run time of each run is less than 30s.
"""

BASEDIR = Path(__file__).resolve().parent.parent

# The driver requires an ontology file (-o). None of the test tasks has an
# ontology, so pass an empty placeholder.
ONTOLOGY_PLACEHOLDER = os.devnull

# Exit code and output of the planner for provably unsolvable tasks
# (utils::ExitCode::SEARCH_UNSOLVABLE).
UNSOLVABLE_EXIT_CODE = 11
UNSOLVABLE_OUTPUT = 'Task is provably unsolvable.'

# Commented instances have costs which are currently ignored
OPTIMAL_PLAN_COSTS = {'domains/airport/p05-airport2-p1.pddl': 21,
                      'domains/blocks/probBLOCKS-4-0.pddl': 6,
                      'domains/gripper/prob01.pddl': 11,
                      # internal (existential) action parameter
                      'domains/hops/prob01.pddl': 3,
                      'domains/movie/prob30.pddl': 7,
                      'domains/openstacks/p01.pddl': 2,
                      'domains/organic-synthesis/p05.pddl': 2}
SEARCH_CONFIGS = ['bfs', 'gbfs']
HEURISTIC_CONFIGS = ['blind']
GENERATOR_CONFIGS = ['full_reducer', 'join', 'join_neg', 'yannakakis']
# Successor generators whose time and memory are compared side by side
COMPARED_GENERATORS = ('join', 'join_neg')

SPECIAL_PLAN_TESTS = [
    {
        'instance': 'domains/blocks/probBLOCKS-4-0.pddl',
        'label': 'probBLOCKS-4-0-clique',
        'cost': 6,
        'validate': True,
        'configs': [('bfs', 'blind', 'clique_bk'),
                    ('bfs', 'blind', 'clique_kckp')],
    },
    {
        'instance': 'domains/object-creation/prob01.pddl',
        'label': 'object-creation-prob01',
        'cost': 1,
        'validate': False,
        'configs': [('bfs', 'blind', 'full_reducer')],
    },
    {
        # Regression test for issue #64: disjunctive preconditions are split
        # into several action schemas with the same name, and the Datalog
        # heuristics used to collapse them into a single action predicate.
        'instance': 'domains/disjunction/prob01.pddl',
        'label': 'disjunction-prob01',
        'cost': 2,
        'validate': True,
        'configs': [('gbfs', 'add', 'full_reducer'),
                    ('gbfs', 'hmax', 'full_reducer'),
                    ('gbfs', 'ff', 'full_reducer'),
                    ('gbfs', 'rff', 'full_reducer')],
    },
    {
        'instance': 'domains/blocks/probBLOCKS-4-0.pddl',
        'label': 'probBLOCKS-4-0-full-novelty',
        'cost': None,
        'validate': True,
        'required_output': ['--full-novelty-check',
                            'Total number of goal atoms:',
                            'Initial heuristic value ',
                            'Starting BFWS',
                            'Using version with R-X',
                            'Initial h-add value of the task:'],
        'configs': [('bfws1-rx', 'blind', 'full_reducer')],
        'extra_args_by_config': {
            ('bfws1-rx', 'blind', 'full_reducer'): ['--full-novelty-check'],
        },
    },
]

HEURISTIC_PLAN_TESTS = [
    {
        'instance': 'domains/blocks/probBLOCKS-4-0.pddl',
        'label': 'probBLOCKS-4-0-heuristics',
        'cost': None,
        'validate': True,
        'required_output': ['Time to evaluate initial state:', 'Initial heuristic value '],
        'configs': [('gbfs', 'goalcount', 'full_reducer'),
                    ('gbfs', 'add', 'full_reducer'),
                    ('gbfs', 'hmax', 'full_reducer'),
                    ('gbfs', 'ff', 'full_reducer'),
                    ('gbfs', 'rff', 'full_reducer')],
    },
    {
        'instance': 'domains/gripper/prob01.pddl',
        'label': 'prob01-heuristics',
        'cost': None,
        'validate': True,
        'required_output': ['Time to evaluate initial state:', 'Initial heuristic value '],
        'configs': [('gbfs', 'goalcount', 'full_reducer'),
                    ('gbfs', 'add', 'full_reducer'),
                    ('gbfs', 'hmax', 'full_reducer'),
                    ('gbfs', 'ff', 'full_reducer'),
                    ('gbfs', 'rff', 'full_reducer')],
    },
    {
        # Datalog heuristics with an internal (existential) action parameter
        'instance': 'domains/hops/prob01.pddl',
        'label': 'hops-prob01-heuristics',
        'cost': None,
        'validate': True,
        'required_output': ['Time to evaluate initial state:', 'Initial heuristic value '],
        'configs': [('gbfs', 'add', 'full_reducer'),
                    ('gbfs', 'hmax', 'full_reducer'),
                    ('gbfs', 'ff', 'full_reducer'),
                    ('gbfs', 'rff', 'full_reducer')],
    },
    {
        'instance': 'domains/movie/prob30.pddl',
        'label': 'prob30-heuristics',
        'cost': None,
        'validate': True,
        'required_output': ['Time to evaluate initial state:', 'Initial heuristic value '],
        'configs': [('gbfs', 'goalcount', 'full_reducer'),
                    ('gbfs', 'add', 'full_reducer'),
                    ('gbfs', 'hmax', 'full_reducer'),
                    ('gbfs', 'ff', 'full_reducer'),
                    ('gbfs', 'rff', 'full_reducer')],
    },
]

NOVELTY_PLAN_TESTS = [
    {
        'instance': 'domains/blocks/probBLOCKS-4-0.pddl',
        'label': 'probBLOCKS-4-0-novelty',
        'cost': None,
        'validate': True,
        'configs': [('bfws1', 'blind', 'full_reducer'),
                    ('bfws1-rx', 'blind', 'full_reducer'),
                    ('alt-bfws1', 'ff', 'full_reducer'),
                    ('dq-bfws1-rx', 'ff', 'full_reducer')],
        'required_output': ['Total number of goal atoms:', 'Initial heuristic value '],
        'extra_args_by_config': {
            ('bfws1-rx', 'blind', 'full_reducer'): ['--novelty-early-stop'],
        },
        'required_output_by_config': {
            ('bfws1', 'blind', 'full_reducer'): ['Starting BFWS'],
            ('bfws1-rx', 'blind', 'full_reducer'): ['Starting BFWS',
                                                    'Using version with R-X',
                                                    'Initial h-add value of the task:'],
            ('alt-bfws1', 'ff', 'full_reducer'): ['Starting AlternatedBFWS',
                                                  'Initial h-add value of the task:'],
            ('dq-bfws1-rx', 'ff', 'full_reducer'): ['Starting Dual-Queue BFWS',
                                                    'Initial h-add value of the task:'],
        },
    },
]

# Negated preconditions, which only the join_neg successor generator supports.
# See dev/domains/negation/README.md.
NEGATION_CASE_COSTS = {'a1': 1, 'a2': 1, 'a3': 1, 'a4': 1, 'a5': 1, 'a5b': 1,
                       'a6': 1, 'a7': 2, 'a10': 1, 'a12': 1, 'a13': 3, 'a14': 5,
                       'a15': 1, 'a16': 1, 'a17': 1}

NEGATION_PLAN_TESTS = [
    {
        'instance': 'domains/negation/pos.pddl',
        'label': 'negation-pos',
        'cost': 21,
        'validate': True,
        'configs': [('bfs', 'blind', 'join_neg'),
                    ('alt-bfws1', 'ff', 'join_neg')],
    },
    {
        # The heuristics are computed from the action schemas, separately from
        # the successor generator. Every plan of pos has cost 21, so the cost is
        # also checked for the non-optimal searches.
        'instance': 'domains/negation/pos.pddl',
        'label': 'negation-pos-heuristics',
        'cost': 21,
        'validate': True,
        'required_output': ['Initial heuristic value '],
        'configs': [('gbfs', 'goalcount', 'join_neg'),
                    ('gbfs', 'add', 'join_neg'),
                    ('gbfs', 'hmax', 'join_neg'),
                    ('gbfs', 'ff', 'join_neg'),
                    ('gbfs', 'rff', 'join_neg'),
                    ('astar', 'hmax', 'join_neg')],
    },
    {
        'instance': 'domains/negation/neg.pddl',
        'label': 'negation-neg',
        'cost': None,
        'validate': False,
        'solvable': False,
        'configs': [('bfs', 'blind', 'join_neg')],
    },
    {
        # IPC 2006 openstacks (ADL): the universal preconditions become negated
        # axioms with an existential variable, so query results are deduplicated.
        'instance': 'domains/openstacks06/p01.pddl',
        'label': 'openstacks06-p01',
        'cost': 23,
        'validate': True,
        'configs': [('bfs', 'blind', 'join_neg'),
                    ('gbfs', 'blind', 'join_neg')],
    },
    {
        # IPC 2004 philosophers: explicit derived predicates (several rules per
        # head, axiom layers 0-2, a nullary axiom head), derived goal atoms.
        'instance': 'domains/philosophers/p01-phil2.pddl',
        'label': 'philosophers-p01',
        'cost': 18,
        'validate': True,
        'configs': [('bfs', 'blind', 'join_neg'),
                    ('gbfs', 'blind', 'join_neg')],
    },
    {
        # Conditional effects: conditions evaluated in the old state, nullary and
        # negated conditions, conditional deletes, a derived predicate as condition.
        'instance': 'domains/conditional-effects/prob01.pddl',
        'label': 'conditional-effects-prob01',
        'cost': 4,
        'validate': True,
        'configs': [('bfs', 'blind', 'join_neg'),
                    ('gbfs', 'blind', 'join_neg')],
    },
] + [
    {
        'instance': 'domains/negation/cases/{}.pddl'.format(case),
        'label': 'negation-{}'.format(case),
        'cost': cost,
        'validate': True,
        'configs': [('bfs', 'blind', 'join_neg')],
    }
    for case, cost in NEGATION_CASE_COSTS.items()
]

CLI_OPTION_TESTS = [
    {
        'name': 'invalid-option',
        'args': ['--foo', 'bar', '-s', 'bfs', '-e', 'blind', '-g', 'join', '-f', 'missing'],
        'expected_code': 1,
        'expected_text': "Unknown option '--foo'.",
    },
    {
        'name': 'invalid-seed',
        'args': ['--seed', 'foo', '-s', 'bfs', '-e', 'blind', '-g', 'join', '-f', 'missing'],
        'expected_code': 1,
        'expected_text': "Invalid unsigned integer value 'foo' for option --seed.",
    },
    {
        'name': 'bool-inline-value',
        'args': ['--full-novelty-check=0',
                 '--novelty-early-stop=false',
                 '-s', 'bfs',
                 '-e', 'blind',
                 '-g', 'join',
                 '-f', 'missing'],
        'expected_code': 33,
        'expected_text': 'Error opening the task file: missing',
    },
]


@dataclass
class TestResult:
    name: str
    domain: str
    instance_name: str
    config: str
    passed: bool
    wall_time: float
    peak_memory_kb: Optional[int]
    expected_cost: Optional[int]
    found_cost: Optional[int]
    plan_valid: Optional[bool]
    # CPU time of the search component only, as reported by the planner
    search_time: Optional[float] = None


class TestRun:
    def __init__(self,
                 instance,
                 config,
                 validate=True,
                 label=None,
                 required_output=None,
                 extra_args=None,
                 solvable=True):
        self.instance = instance
        self.search = config[0]
        self.heuristic = config[1]
        self.generator = config[2]
        self.validate = validate
        self.label = label
        self.required_output = list(required_output or [])
        self.extra_args = extra_args or []
        self.solvable = solvable
        if not solvable:
            self.required_output.append(UNSOLVABLE_OUTPUT)

    def get_config(self):
        return "{}, {}, and {}".format(self.search,
                                       self.heuristic,
                                       self.generator)

    @property
    def name(self):
        if self.label is not None:
            instance_short = self.label
        else:
            instance_short = Path(self.instance).stem
        return "{}[{},{},{}]".format(instance_short, self.search,
                                     self.heuristic, self.generator)

    @property
    def domain(self):
        """Extract domain name from path like 'domains/blocks/prob.pddl'."""
        return Path(self.instance).parts[1]

    @property
    def instance_name(self):
        return Path(self.instance).stem

    @property
    def config(self):
        return "{},{},{}".format(self.search, self.heuristic, self.generator)

    def __str__(self):
        return "{} with {}".format(self.instance, self.get_config())

    def execute(self, cmd):
        """Run cmd and return its output. Raise CalledProcessError if the
        exit code is not the expected one for a (un)solvable task."""
        expected_code = 0 if self.solvable else UNSOLVABLE_EXIT_CODE
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        if proc.returncode != expected_code:
            raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout)
        return proc.stdout

    def run(self):
        """Run the planner and return (output_bytes, wall_time_s, peak_memory_kb)."""
        cmd = [str(BASEDIR / 'powerlifted.py'),
               '-i', str(BASEDIR / 'dev' / self.instance),
               '-o', ONTOLOGY_PLACEHOLDER,
               '-s', self.search,
               '-e', self.heuristic,
               '-g', self.generator]
        if self.validate:
            cmd.append('--validate')
        cmd.extend(self.extra_args)

        start = timeit.default_timer()
        # Use time to capture peak RSS if available (GNU time on Linux,
        # BSD time on macOS)
        time_bin = '/usr/bin/time'
        peak_kb = None
        if os.path.isfile(time_bin):
            time_output_file = '/tmp/powerlifted_test_time.tmp'
            time_flag = '-l' if sys.platform == 'darwin' else '-v'
            full_cmd = [time_bin, time_flag, '-o', time_output_file] + cmd
            output = self.execute(full_cmd)
            wall_time = timeit.default_timer() - start
            try:
                with open(time_output_file) as f:
                    for line in f:
                        if 'Maximum resident set size' in line:
                            # GNU time: "Maximum resident set size (kbytes): N"
                            peak_kb = int(line.strip().split()[-1])
                        elif 'maximum resident set size' in line:
                            # BSD time: "N  maximum resident set size", in bytes
                            peak_kb = int(line.split()[0]) // 1024
            except (OSError, ValueError):
                pass
        else:
            output = self.execute(cmd)
            wall_time = timeit.default_timer() - start

        return output, wall_time, peak_kb

    def evaluate(self, output, optimal_cost, wall_time, peak_kb):
        """Evaluate output and return a TestResult."""
        plan_length_found = None
        plan_valid = None
        search_time = None
        decoded_output = output.decode('utf-8', errors='replace')
        for line in output.splitlines():
            if b'Total plan cost:' in line:
                plan_length_found = int(line.split()[3])
            if b'Plan valid' in line:
                plan_valid = True
            if line.startswith(b'Total time:'):
                search_time = float(line.split()[2])

        passed = True
        if not self.solvable:
            passed = (plan_length_found is None)
        elif optimal_cost is not None:
            passed = (plan_length_found == optimal_cost)
        elif plan_length_found is None:
            passed = False
        if self.validate and not plan_valid:
            passed = False
        elif plan_valid is False:
            passed = False
        for marker in self.required_output:
            if marker not in decoded_output:
                passed = False

        status = "PASSED" if passed else "FAILED"
        details = ""
        if not passed:
            if not self.solvable and plan_length_found is not None:
                details += " [expected unsolvable, found plan with cost: {}]".format(
                    plan_length_found)
            elif optimal_cost is not None and plan_length_found != optimal_cost:
                details += " [expected: {}, found: {}]".format(
                    optimal_cost, plan_length_found)
            elif optimal_cost is None and plan_length_found is None:
                details += " [plan cost not reported]"
            if self.validate and not plan_valid:
                details += " [plan was not validated]"
            elif plan_valid is False:
                details += " [VAL did not validate the plan]"
            for marker in self.required_output:
                if marker not in decoded_output:
                    details += " [missing output: '{}']".format(marker)

        time_str = "{:.2f}s".format(wall_time)
        mem_str = "{:.1f}MB".format(peak_kb / 1024) if peak_kb else "N/A"
        print("{} {} (time: {}, mem: {}){}".format(
            status, self, time_str, mem_str, details))

        return TestResult(
            name=self.name,
            domain=self.domain,
            instance_name=self.instance_name,
            config=self.config,
            passed=passed,
            wall_time=wall_time,
            peak_memory_kb=peak_kb,
            expected_cost=optimal_cost,
            found_cost=plan_length_found,
            plan_valid=plan_valid,
            search_time=search_time,
        )

    def remove_plan_file(self):
        for plan_file in ('sas_plan', 'plan'):
            if os.path.isfile(plan_file):
                os.remove(plan_file)
        for plan_path in Path('.').glob('plan.*'):
            if plan_path.is_file():
                plan_path.unlink()


def run_cli_option_test(test):
    search_binary = BASEDIR / 'builds' / 'release' / 'search' / 'search'
    cmd = [str(search_binary)] + test['args']
    start = timeit.default_timer()
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    wall_time = timeit.default_timer() - start
    output = proc.stdout.decode('utf-8', errors='replace')

    passed = proc.returncode == test['expected_code'] and test['expected_text'] in output
    status = 'PASSED' if passed else 'FAILED'
    details = ''
    if proc.returncode != test['expected_code']:
        details += ' [expected exit: {}, found: {}]'.format(
            test['expected_code'], proc.returncode)
    if test['expected_text'] not in output:
        details += " [missing output: '{}']".format(test['expected_text'])

    print("{} cli option test '{}' (time: {:.2f}s){}".format(
        status, test['name'], wall_time, details))

    return TestResult(
        name='cli-option-{}'.format(test['name']),
        domain='cli',
        instance_name=test['name'],
        config='search-options',
        passed=passed,
        wall_time=wall_time,
        peak_memory_kb=None,
        expected_cost=None,
        found_cost=None,
        plan_valid=None,
    )


def run_plan_test_cases(results, test_cases):
    for test_case in test_cases:
        for config in test_case['configs']:
            required_output = list(test_case.get('required_output', []))
            required_output.extend(test_case.get('required_output_by_config', {}).get(config, []))
            test = TestRun(test_case['instance'],
                           config,
                           validate=test_case['validate'],
                           label=test_case['label'],
                           required_output=required_output,
                           extra_args=test_case.get('extra_args_by_config', {}).get(config, []),
                           solvable=test_case.get('solvable', True))
            try:
                output, wall_time, peak_kb = test.run()
                result = test.evaluate(output, test_case['cost'], wall_time, peak_kb)
            except subprocess.CalledProcessError as e:
                print("FAILED {} (process exited with code {})".format(
                    test, e.returncode))
                result = TestResult(
                    name=test.name,
                    domain=test.domain,
                    instance_name=test.instance_name,
                    config=test.config,
                    passed=False,
                    wall_time=0,
                    peak_memory_kb=None,
                    expected_cost=test_case['cost'],
                    found_cost=None,
                    plan_valid=None)
            results.append(result)
            test.remove_plan_file()


def print_summary_table(results, total_time):
    """Print a formatted summary table of all test results."""
    w = 109
    print("\n" + "=" * w)
    print("SUMMARY")
    print("=" * w)

    # Header
    print("{:<18} {:<25} {:<28} {:>6} {:>8} {:>8} {:>8}".format(
        "Domain", "Instance", "Config", "Status", "Time", "Search", "Memory"))
    print("-" * w)

    for r in results:
        status = "OK" if r.passed else "FAIL"
        time_str = "{:.2f}s".format(r.wall_time)
        search_str = "{:.3f}s".format(r.search_time) if r.search_time is not None else "N/A"
        mem_str = "{:.1f}MB".format(r.peak_memory_kb / 1024) if r.peak_memory_kb else "N/A"
        print("{:<18} {:<25} {:<28} {:>6} {:>8} {:>8} {:>8}".format(
            r.domain[:18], r.instance_name[:25], r.config[:28],
            status, time_str, search_str, mem_str))

    print("-" * w)
    passes = sum(1 for r in results if r.passed)
    failures = sum(1 for r in results if not r.passed)
    total = passes + failures
    times = [r.wall_time for r in results]
    print("Passed: {}/{}  |  Total time: {:.2f}s  |  "
          "Slowest: {:.2f}s  |  Mean: {:.2f}s".format(
              passes, total, total_time,
              max(times) if times else 0,
              sum(times) / len(times) if times else 0))
    if failures > 0:
        print("FAILED tests:")
        for r in results:
            if not r.passed:
                print("  - {}".format(r.name))
    print("=" * w)


def store_results(results, filepath):
    """Save timing results to a JSON file."""
    data = {}
    for r in results:
        data[r.name] = {
            'wall_time': r.wall_time,
            'search_time': r.search_time,
            'peak_memory_kb': r.peak_memory_kb,
            'passed': r.passed,
        }
    with open(filepath, 'w') as f:
        json.dump(data, f, indent=2)
    print("Results saved to {}".format(filepath))


def print_generator_comparison(results, generators):
    """Print search time and peak memory of two successor generators side by
    side, for each instance and search/heuristic configuration run with both.
    Ratios are second / first generator."""
    first, second = generators
    by_config = {}
    for r in results:
        search_heuristic, _, generator = r.config.rpartition(',')
        if generator in generators:
            key = (r.domain, r.instance_name, search_heuristic)
            by_config.setdefault(key, {})[generator] = r
    rows = [(key, gens[first], gens[second]) for key, gens in by_config.items()
            if first in gens and second in gens]
    if not rows:
        return

    def fmt_time(t):
        return "{:.3f}s".format(t) if t is not None else "N/A"

    def fmt_mem(kb):
        return "{:.1f}MB".format(kb / 1024) if kb else "N/A"

    def fmt_ratio(a, b):
        if not a or b is None:
            return "N/A"
        return "{:.2f}x".format(b / a) if b / a >= 0.01 else "<0.01x"

    w = 109
    print("\n" + "=" * w)
    print("GENERATORS: {} vs. {} (search time: CPU time of the search component; "
          "memory: peak of all processes)".format(first, second))
    print("=" * w)
    print("{:<50} {:^27}  {:^27}".format("", "Search time", "Memory"))
    print("{:<18} {:<20} {:<10} {:>9} {:>9} {:>7}  {:>9} {:>9} {:>7}".format(
        "Domain", "Instance", "Config", first[:9], second[:9], "Ratio",
        first[:9], second[:9], "Ratio"))
    print("-" * w)
    for (domain, instance, search_heuristic), a, b in rows:
        failed = "" if a.passed and b.passed else "  (FAILED)"
        print("{:<18} {:<20} {:<10} {:>9} {:>9} {:>7}  {:>9} {:>9} {:>7}{}".format(
            domain[:18], instance[:20], search_heuristic[:10],
            fmt_time(a.search_time), fmt_time(b.search_time),
            fmt_ratio(a.search_time, b.search_time),
            fmt_mem(a.peak_memory_kb), fmt_mem(b.peak_memory_kb),
            fmt_ratio(a.peak_memory_kb, b.peak_memory_kb), failed))
    print("-" * w)
    total_a = sum(a.search_time or 0 for _, a, _ in rows)
    total_b = sum(b.search_time or 0 for _, _, b in rows)
    print("{:<50} {:>9} {:>9} {:>7}".format(
        "Total", fmt_time(total_a), fmt_time(total_b), fmt_ratio(total_a, total_b)))
    print("=" * w)


def compare_results(results, filepath):
    """Compare current results against previously saved results."""
    try:
        with open(filepath) as f:
            previous = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print("Could not load results {}: {}".format(filepath, e))
        return

    w = 100
    print("\n" + "=" * w)
    print("COMPARISON vs: {}".format(filepath))
    print("=" * w)
    print("{:<18} {:<25} {:<28} {:>10} {:>10} {:>10}".format(
        "Domain", "Instance", "Config", "Previous", "Current", "Change"))
    print("-" * w)

    for r in results:
        if r.name not in previous:
            print("{:<18} {:<25} {:<28} {:>10} {:>10} {:>10}".format(
                r.domain[:18], r.instance_name[:25], r.config[:28],
                "N/A", "{:.2f}s".format(r.wall_time), "new"))
            continue
        b = previous[r.name]
        b_time = b['wall_time']
        change = (r.wall_time - b_time) / b_time * 100 if b_time > 0 else 0
        marker = ""
        if change > 20:
            marker = " SLOWER"
        elif change < -20:
            marker = " FASTER"
        print("{:<18} {:<25} {:<28} {:>10} {:>10} {:>9.0f}%{}".format(
            r.domain[:18], r.instance_name[:25], r.config[:28],
            "{:.2f}s".format(b_time),
            "{:.2f}s".format(r.wall_time),
            change,
            marker))

    print("=" * w)


def parse_options():
    parser = argparse.ArgumentParser(
        description='Run regression tests for the Powerlifted planner.')
    parser.add_argument('--minimal', action='store_true',
                        help='Use minimal test set.')
    parser.add_argument('--store-results', metavar='FILE',
                        help='Save timing results to a JSON file.')
    parser.add_argument('--compare-results', metavar='FILE',
                        help='Compare results against a previously saved JSON file.')
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_options()

    plan_costs = dict(OPTIMAL_PLAN_COSTS)
    search_configs = list(SEARCH_CONFIGS)
    heuristic_configs = list(HEURISTIC_CONFIGS)
    generator_configs = list(GENERATOR_CONFIGS)
    heuristic_plan_tests = list(HEURISTIC_PLAN_TESTS)
    novelty_plan_tests = list(NOVELTY_PLAN_TESTS)

    if args.minimal:
        plan_costs = {'domains/blocks/probBLOCKS-4-0.pddl': 6,
                      'domains/gripper/prob01.pddl': 11,
                      'domains/movie/prob30.pddl': 7}
        search_configs = ['bfs', 'gbfs']
        heuristic_configs = ['blind']
        generator_configs = ['full_reducer', 'yannakakis']

    start = timeit.default_timer()
    results = []

    for instance, cost in plan_costs.items():
        for config in product(search_configs, heuristic_configs, generator_configs):
            test = TestRun(instance, config)
            try:
                output, wall_time, peak_kb = test.run()
                result = test.evaluate(output, cost, wall_time, peak_kb)
            except subprocess.CalledProcessError as e:
                print("FAILED {} (process exited with code {})".format(
                    test, e.returncode))
                result = TestResult(
                    name=test.name, domain=test.domain,
                    instance_name=test.instance_name, config=test.config,
                    passed=False, wall_time=0, peak_memory_kb=None,
                    expected_cost=cost, found_cost=None, plan_valid=None)
            results.append(result)
            test.remove_plan_file()

    run_plan_test_cases(results, SPECIAL_PLAN_TESTS)
    run_plan_test_cases(results, heuristic_plan_tests)
    run_plan_test_cases(results, novelty_plan_tests)
    run_plan_test_cases(results, NEGATION_PLAN_TESTS)

    for cli_test in CLI_OPTION_TESTS:
        results.append(run_cli_option_test(cli_test))

    total_time = timeit.default_timer() - start
    print_summary_table(results, total_time)
    print_generator_comparison(results, COMPARED_GENERATORS)

    if args.store_results:
        store_results(results, args.store_results)

    if args.compare_results:
        compare_results(results, args.compare_results)

    failures = sum(1 for r in results if not r.passed)
    sys.exit(1 if failures > 0 else 0)
