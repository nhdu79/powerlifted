#! /usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import json
import os
import re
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
performance metrics (wall time, peak memory) and the search behaviour (plan,
plan cost, expanded/generated/evaluated states) per test.

The expected run time of each run is less than 30s.
"""

BASEDIR = Path(__file__).resolve().parent.parent

# The driver requires an ontology file (-o). None of the test tasks has an
# ontology, so pass an empty placeholder.
ONTOLOGY_PLACEHOLDER = os.devnull

# Build used by all tests: 'release', or 'debug' with --debug (checks the asserts).
BUILD = 'release'


def search_binary():
    return BASEDIR / 'builds' / BUILD / 'search' / 'search'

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
GENERATOR_CONFIGS = ['join']

SPECIAL_PLAN_TESTS = [
    {
        # Regression test for issue #64: disjunctive preconditions are split
        # into several action schemas with the same name, and the Datalog
        # heuristics used to collapse them into a single action predicate.
        'instance': 'domains/disjunction/prob01.pddl',
        'label': 'disjunction-prob01',
        'cost': 2,
        'validate': True,
        'configs': [('gbfs', 'add', 'join'),
                    ('gbfs', 'hmax', 'join'),
                    ('gbfs', 'ff', 'join'),
                    ('gbfs', 'rff', 'join')],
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
        'configs': [('bfws1-rx', 'blind', 'join')],
        'extra_args_by_config': {
            ('bfws1-rx', 'blind', 'join'): ['--full-novelty-check'],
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
        'configs': [('gbfs', 'goalcount', 'join'),
                    ('gbfs', 'add', 'join'),
                    ('gbfs', 'hmax', 'join'),
                    ('gbfs', 'ff', 'join'),
                    ('gbfs', 'rff', 'join')],
    },
    {
        'instance': 'domains/gripper/prob01.pddl',
        'label': 'prob01-heuristics',
        'cost': None,
        'validate': True,
        'required_output': ['Time to evaluate initial state:', 'Initial heuristic value '],
        'configs': [('gbfs', 'goalcount', 'join'),
                    ('gbfs', 'add', 'join'),
                    ('gbfs', 'hmax', 'join'),
                    ('gbfs', 'ff', 'join'),
                    ('gbfs', 'rff', 'join')],
    },
    {
        # Datalog heuristics with an internal (existential) action parameter
        'instance': 'domains/hops/prob01.pddl',
        'label': 'hops-prob01-heuristics',
        'cost': None,
        'validate': True,
        'required_output': ['Time to evaluate initial state:', 'Initial heuristic value '],
        'configs': [('gbfs', 'add', 'join'),
                    ('gbfs', 'hmax', 'join'),
                    ('gbfs', 'ff', 'join'),
                    ('gbfs', 'rff', 'join')],
    },
    {
        'instance': 'domains/movie/prob30.pddl',
        'label': 'prob30-heuristics',
        'cost': None,
        'validate': True,
        'required_output': ['Time to evaluate initial state:', 'Initial heuristic value '],
        'configs': [('gbfs', 'goalcount', 'join'),
                    ('gbfs', 'add', 'join'),
                    ('gbfs', 'hmax', 'join'),
                    ('gbfs', 'ff', 'join'),
                    ('gbfs', 'rff', 'join')],
    },
]

NOVELTY_PLAN_TESTS = [
    {
        'instance': 'domains/blocks/probBLOCKS-4-0.pddl',
        'label': 'probBLOCKS-4-0-novelty',
        'cost': None,
        'validate': True,
        'configs': [('bfws1', 'blind', 'join'),
                    ('bfws1-rx', 'blind', 'join'),
                    ('alt-bfws1', 'ff', 'join'),
                    ('dq-bfws1-rx', 'ff', 'join')],
        'required_output': ['Total number of goal atoms:', 'Initial heuristic value '],
        'extra_args_by_config': {
            ('bfws1-rx', 'blind', 'join'): ['--novelty-early-stop'],
        },
        'required_output_by_config': {
            ('bfws1', 'blind', 'join'): ['Starting BFWS'],
            ('bfws1-rx', 'blind', 'join'): ['Starting BFWS',
                                                    'Using version with R-X',
                                                    'Initial h-add value of the task:'],
            ('alt-bfws1', 'ff', 'join'): ['Starting AlternatedBFWS',
                                                  'Initial h-add value of the task:'],
            ('dq-bfws1-rx', 'ff', 'join'): ['Starting Dual-Queue BFWS',
                                                    'Initial h-add value of the task:'],
        },
    },
]

# Negated preconditions.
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
        'configs': [('bfs', 'blind', 'join'),
                    ('alt-bfws1', 'ff', 'join')],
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
        'configs': [('gbfs', 'goalcount', 'join'),
                    ('gbfs', 'add', 'join'),
                    ('gbfs', 'hmax', 'join'),
                    ('gbfs', 'ff', 'join'),
                    ('gbfs', 'rff', 'join'),
                    ('astar', 'hmax', 'join')],
    },
    {
        'instance': 'domains/negation/neg.pddl',
        'label': 'negation-neg',
        'cost': None,
        'validate': False,
        'solvable': False,
        'configs': [('bfs', 'blind', 'join')],
    },
    {
        # IPC 2006 openstacks (ADL): the universal preconditions become negated
        # axioms with an existential variable, so query results are deduplicated.
        'instance': 'domains/openstacks06/p01.pddl',
        'label': 'openstacks06-p01',
        'cost': 23,
        'validate': True,
        'configs': [('bfs', 'blind', 'join'),
                    ('gbfs', 'blind', 'join')],
    },
    {
        # IPC 2004 philosophers: explicit derived predicates (several rules per
        # head, axiom layers 0-2, a nullary axiom head), derived goal atoms.
        'instance': 'domains/philosophers/p01-phil2.pddl',
        'label': 'philosophers-p01',
        'cost': 18,
        'validate': True,
        'configs': [('bfs', 'blind', 'join'),
                    ('gbfs', 'blind', 'join')],
    },
    {
        # Conditional effects: conditions evaluated in the old state, nullary and
        # negated conditions, conditional deletes, a derived predicate as condition.
        'instance': 'domains/conditional-effects/prob01.pddl',
        'label': 'conditional-effects-prob01',
        'cost': 4,
        'validate': True,
        'configs': [('bfs', 'blind', 'join'),
                    ('gbfs', 'blind', 'join')],
    },
] + [
    {
        'instance': 'domains/negation/cases/{}.pddl'.format(case),
        'label': 'negation-{}'.format(case),
        'cost': cost,
        'validate': True,
        'configs': [('bfs', 'blind', 'join')],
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
    # search statistics as reported by the planner
    expanded: Optional[int] = None
    generated: Optional[int] = None
    evaluated: Optional[int] = None
    # plan actions, without comments
    plan: Optional[list] = None


# "Expanded 42 state(s)." etc., printed by SearchStatistics::print_detailed_statistics
STATISTICS_PATTERN = re.compile(rb'^(Expanded|Generated|Evaluated) (\d+) state\(s\)\.')

# Keys compared by --compare-results besides the time
BEHAVIOUR_KEYS = ['found_cost', 'plan', 'expanded', 'generated', 'evaluated']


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
            # include the domain: instance names like prob01 occur in several domains
            instance_short = "{}-{}".format(self.domain, Path(self.instance).stem)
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
        if BUILD == 'debug':
            cmd.append('--debug')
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
        statistics = {}
        decoded_output = output.decode('utf-8', errors='replace')
        for line in output.splitlines():
            if b'Total plan cost:' in line:
                plan_length_found = int(line.split()[3])
            if b'Plan valid' in line:
                plan_valid = True
            if line.startswith(b'Total time:'):
                search_time = float(line.split()[2])
            match = STATISTICS_PATTERN.match(line)
            if match:
                # keep the last value if the statistics are printed several times
                statistics[match.group(1).decode().lower()] = int(match.group(2))
        plan = self.read_plan()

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
            expanded=statistics.get('expanded'),
            generated=statistics.get('generated'),
            evaluated=statistics.get('evaluated'),
            plan=plan,
        )

    @staticmethod
    def read_plan():
        """Return the actions of the plan file written by the driver
        (default name 'plan'), without comments, or None if there is none."""
        if not os.path.isfile('plan'):
            return None
        actions = []
        with open('plan') as f:
            for line in f:
                action = line.split(';', 1)[0].strip()
                if action:
                    actions.append(action)
        return actions

    def remove_plan_file(self):
        for plan_file in ('sas_plan', 'plan'):
            if os.path.isfile(plan_file):
                os.remove(plan_file)
        for plan_path in Path('.').glob('plan.*'):
            if plan_path.is_file():
                plan_path.unlink()


def run_cli_option_test(test):
    cmd = [str(search_binary())] + test['args']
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
    """Save timing results and the search behaviour to a JSON file."""
    data = {}
    for r in results:
        data[r.name] = {
            'wall_time': r.wall_time,
            'search_time': r.search_time,
            'peak_memory_kb': r.peak_memory_kb,
            'passed': r.passed,
            'found_cost': r.found_cost,
            'expanded': r.expanded,
            'generated': r.generated,
            'evaluated': r.evaluated,
            'plan': r.plan,
        }
    with open(filepath, 'w') as f:
        json.dump(data, f, indent=2)
    print("Results saved to {}".format(filepath))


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
    compare_behaviour(results, previous)


def compare_behaviour(results, previous):
    """Report tests whose plan, plan cost or search statistics differ from the
    previous results. Keys missing in the previous results are skipped."""
    print("\nSEARCH BEHAVIOUR vs. previous results (plan, cost, expanded/generated/evaluated):")
    changed = 0
    compared = 0
    for r in results:
        b = previous.get(r.name)
        if b is None:
            continue
        current = {key: getattr(r, key) for key in BEHAVIOUR_KEYS}
        keys = [key for key in BEHAVIOUR_KEYS if key in b]
        if not keys:
            continue
        compared += 1
        diffs = []
        for key in keys:
            if b[key] == current[key]:
                continue
            if key == 'plan':
                diffs.append("plan differs ({} vs. {} actions)".format(
                    len(b[key]) if b[key] is not None else "no plan",
                    len(current[key]) if current[key] is not None else "no plan"))
            else:
                diffs.append("{}: {} -> {}".format(key, b[key], current[key]))
        if diffs:
            changed += 1
            print("  {}: {}".format(r.name, "; ".join(diffs)))
    if compared == 0:
        print("  (the previous results contain no plans, costs or statistics)")
    elif changed == 0:
        print("  no differences in {} compared tests".format(compared))
    else:
        print("  {} of {} compared tests differ".format(changed, compared))


def parse_options():
    parser = argparse.ArgumentParser(
        description='Run regression tests for the Powerlifted planner.')
    parser.add_argument('--minimal', action='store_true',
                        help='Use minimal test set.')
    parser.add_argument('--debug', action='store_true',
                        help='Use the debug build (builds/debug, built with '
                             '"build.py --debug"), so that asserts are checked.')
    parser.add_argument('--store-results', metavar='FILE',
                        help='Save timing results, plans and search statistics to a JSON file.')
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

    if args.debug:
        BUILD = 'debug'
    if not search_binary().is_file():
        sys.exit("No {} build found at {}. Build it first with: python3 build.py{}".format(
            BUILD, search_binary(), ' --debug' if args.debug else ''))
    print("Using the {} build: {}".format(BUILD, search_binary()))

    if args.minimal:
        plan_costs = {'domains/blocks/probBLOCKS-4-0.pddl': 6,
                      'domains/gripper/prob01.pddl': 11,
                      'domains/movie/prob30.pddl': 7}
        search_configs = ['bfs', 'gbfs']
        heuristic_configs = ['blind']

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

    if args.store_results:
        store_results(results, args.store_results)

    if args.compare_results:
        compare_results(results, args.compare_results)

    failures = sum(1 for r in results if not r.passed)
    sys.exit(1 if failures > 0 else 0)
