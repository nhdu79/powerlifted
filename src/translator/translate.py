#! /usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import signal
import sys
import traceback

from collections import defaultdict
from itertools import chain


def python_version_supported():
    major, minor = sys.version_info[:2]
    return (major == 2 and minor >= 7) or (major, minor) >= (3, 2)


if not python_version_supported():
    sys.exit("Error: Translator only supports Python >= 2.7 and Python >= 3.2.")

import axiom_rules
import compile_types
import normalize
import options
import ontology
import pddl_parser
import pddl
import reachability
import remove_predicates
import static_predicates
import timers
from rules import format_rule
from rules.atoms import is_variable

DEBUG = False

## For a full list of exit codes, please see driver/returncodes.py. Here,
## we only list codes that are used by the translator component of the planner.
TRANSLATE_OUT_OF_MEMORY = 20
TRANSLATE_OUT_OF_TIME = 21

native_stdout = sys.stdout

def test_if_experiment(test):
    if test:
        sys.exit(0)


def perform_sanity_checks(task):
    for pred in task.predicates:
        assert not pred.name.startswith("action_"), "Predicate name cannot start with \'action_\'."

def main():
    timer = timers.Timer()

    with timers.timing("Parsing", True):
        task = pddl_parser.open(
            domain_filename=options.domain, task_filename=options.task)

    print('Processing task', task.task_name)
    with timers.timing("Normalizing task"):
        normalize.normalize(task)

    if options.unit_cost:
        with timers.timing("Transforming into unit cost task"):
            transform_into_unit_cost(task)

    with timers.timing("Performing sanity checks..."):
        perform_sanity_checks(task)

    with timers.timing("Compiling types into unary predicates"):
        g = compile_types.compile_types(task)

    with timers.timing("Computing axiom stratification"):
        axiom_layers = axiom_rules.handle_axioms(task.axioms,
                                                 options.layer_strategy)

    with timers.timing("Checking static predicates"):
        static_pred = static_predicates.check(task)

    # TODO GR we need to replace more complicated goals with axioms (as in Fast
    # Downward)
    assert isinstance(task.goal, pddl.Conjunction) or \
           isinstance(task.goal, pddl.Atom) or \
           isinstance(task.goal, pddl.NegatedAtom) or \
           isinstance(task.goal, pddl.MinimalKnowledgeOperator), \
        "Goal is not conjunctive."

    # TODO GR this needs to be extended to conditional effects and axioms
    if options.ground_state_representation:
        raise NotImplementedError("'Ground state representation' is currently "
                                  "not supported. See TODO in translate.py")
        with timers.timing("Generating complete initial state"):
            reachability.generate_overapproximated_reachable_atoms(task, g)

    get_initial_state_size(static_pred, task)

    if options.verbose_data:
        print("%s %s: initial state size %d : time %s" % (
            os.path.basename(os.path.dirname(options.domain)),
            os.path.basename(options.task), len(task.init), timer))
    test_if_experiment(options.test_experiment)

    # Preprocess a dict of supertypes for every type from the TypeGraph
    with timers.timing("Getting dictionary of types"):
        types_dict = get_types_dict(g)

    # Sets output file from options
    if os.path.isfile(options.output_file):
        print("WARNING: file %s already exists, it will be overwritten" %
              options.output_file)
    output = open(options.output_file, "w")

    with timers.timing("Removing function symbols from initial state"):
        remove_functions_from_initial_state(task)

    with timers.timing("Removing unused predicate symbols"):
        remove_predicates.remove_unused_predicate_symbols(task)

    if is_trivially_unsolvable(task, static_pred):
        output_trivially_unsolvable_task()
        sys.exit(0)

    if options.ontology is not None:
        with timers.timing("Processing ontology and MKOs"):
            ontology.process_ontology(
                task,
                options.ontology,
                clipper_path=options.clipper,
                verbose=options.verbose_data,
                functional_ontology_path=options.konclude_ontology_file,
            )

    with timers.timing("Removing unused predicate symbols"):
        remove_static_predicates_from_goal(task, static_pred)

    with timers.timing("Printing names and representation type"):
        print_names_and_representation(output, task.domain_name, task.task_name)

    with timers.timing("Printing types"):
        type_index = {}
        print_types(output, task, type_index)

    with timers.timing("Printing predicates"):
        predicate_index = {}
        print_predicates(output, task, predicate_index, type_index)

    with timers.timing("Printing objects (i.e., constants)"):
        object_index = {}
        print_objects(output, task, object_index, type_index, types_dict)

    with timers.timing("Printing initial state"):
        atom_index = {}
        print_initial_state(output, task, atom_index, object_index, predicate_index)

    with timers.timing("Printing goal"):
        print_goal(output, task, atom_index, object_index, predicate_index)

    with timers.timing("Printing action schemas"):
        print_action_schemas(output, task, object_index, predicate_index, type_index)

    with timers.timing("Printing axiom schemas"):
        print_axiom_schemas(output, task, object_index, predicate_index, type_index)

    with timers.timing("Printing rules"):
        print_rules(
            output,
            "LOWERBOUND-RULES",
            getattr(task, "lowerbound_rules", []),
            object_index,
            predicate_index,
        )
        print_complements(
            output, getattr(task, "lowerbound_complements", []), predicate_index
        )
        print_rules(
            output,
            "UPPERBOUND-RULES",
            getattr(task, "upperbound_rules", []),
            object_index,
            predicate_index,
        )

    with timers.timing("Translating mko atoms into SPARQL", block=True):
        # After print_action_schemas, which puts the actions in their order.
        konclude_queries = ontology.konclude_queries(task)

    with timers.timing("Printing ontology"):
        print_ontology(output, getattr(task, "konclude_ontology", None), predicate_index)
        print_konclude_queries(
            output, konclude_queries, object_index, predicate_index
        )

    print("Total translation time:", timer.get_cpu_time())

    return


def transform_into_unit_cost(task):
    for action in task.actions:
        action.cost = 1


def print_literal(literal, output, parameter_index, object_index, predicate_index,
                  fresh_var_names=(), with_mko=False):
    args_list = []
    for x in literal.args:
        if x in parameter_index:
            if x in fresh_var_names:
                # If it is a fresh variable
                args_list += ['f', str(parameter_index[x])]
            else:
                # If it is a parameter
                args_list += ['p', str(parameter_index[x])]
        else:
            # Otherwise, it is a constant
            args_list += ['c', str(object_index[x])]
    # Condition literals (with_mko) end with their mko flag, see
    # print_action_schemas.
    mko = [int(literal.mko)] if with_mko else []
    print(literal.predicate, predicate_index[literal.predicate],
          int(literal.negated),
          len(literal.args),
          ' '.join(args_list),
          *mko,
          file=output)


def print_condition(cond, parameter_index, object_index, predicate_index,
                    output):
    """Assumes that cond is a literal, conjunction of literals or truth."""
    conds = sorted(cond.get_literal_tuple())
    print(len(conds), file=output)
    for literal in conds:
        print_literal(literal, output, parameter_index, object_index,
                      predicate_index, with_mko=True)


def print_parameters_and_get_index(parameters, type_index, output):
    """ List all parameters, one in each line, containing
        - parameter name
        - parameter index
        - index of the parameter type
        
        Returns a dictionary with the parameter indices.
    """
    parameter_index = {}
    for index, par in enumerate(parameters):
        assert par.name not in parameter_index
        parameter_index[par.name] = index
        print(par.name, index, type_index[par.type_name], file=output)

    return parameter_index

def print_action_schemas(output, task, object_index, predicate_index, type_index):
    # Action schemas are defined as follow
    # - First, a canary and the number of action schemas
    # - Then a list of action schemas, each one having
    #    - action name
    #    - action cost
    #    - number of action parameters
    #	 - number of external parameters (cf. initializer of pddl.Action)
    #    - number of fresh variables (i.e., variables that will be instantiated by new objects)
    # - Then we list all parameters, one in each line, containing
    #    - parameter name
    #    - parameter index
    #    - index of the parameter type
    # - Next we list all fresh variables, one in each line, containing
    #    - fresh variable name
    #    - index
    #    - index of its type
    # - Next we print the size of the precondition
    # - We then list all precondition of the action schema. one in each line
    #   printing the following attributes
    #    - predicate name
    #    - predicate index
    #    - boolean variable saying if its negated or not
    #    - number of predicate arguments
    #    - list of pairs in the format (O, i), where O is 'c' if it is a
    #      constant and 'p' if it is a parameter. In the case it is a constant,
    #      'i' is its object index; otherwise it is the parameter index
    #    - mko flag: 1 if the atom stands for an mko, i.e. is evaluated
    #      w.r.t. the LB/UB rules, 0 if it is evaluated on the state
    # - Next, we print the number of effects, followed by the information for
    #   each effect as follows:
    # - Next, we output similar information for the effects
    #    - predicate name of the affected literal
    #    - predicate index
    #    - boolean variable saying if its negated or not
    #    - number of predicate arguments
    #    - list of pairs in the format (O, i), where O is 'c' if it is a
    #      constant, O is 'p' if it is a parameter, and O is 'f' if it is a fresh variable.
    #      In the case it is a constant, 'i' is its object index; otherwise it is the variable index.
    #    - number of effect conditions
    #    - We then print all effect conditions, one in each line in the same
    #      format as the action preconditions


    task.actions = [a for a in task.actions if not isinstance(a.precondition,
                                                              pddl.Falsity)]
    task.actions.sort(key=lambda ac: ac.name)
    print("ACTION-SCHEMAS %d" % len(task.actions), file=output)
    for action in task.actions:
        if action.cost is None:
            action.cost = 0
        if isinstance(action.cost, pddl.Increase):
            if isinstance(action.cost.expression, pddl.NumericConstant):
                action.cost = action.cost.expression.value
            else:
                action.cost = 1
        assert isinstance(action.effects, list)

        fresh_vars = set()
        fresh_var_names = set() # set like the one above to make output code easier
        for eff in action.effects:
            for v in eff.parameters:
                fresh_vars.add(v)
                fresh_var_names.add(v.name)
        fresh_vars = list(fresh_vars)
        fresh_vars.sort()
        print(action.name, action.cost, len(list(action.parameters)),
              action.num_external_parameters, len(fresh_vars), file=output)
        params = chain(action.parameters, fresh_vars) # generator; only use once
        parameter_index = print_parameters_and_get_index(params, type_index,
                                                         output)
        print_condition(action.precondition, parameter_index, object_index,
                        predicate_index, output)

        # Delete effects first to guarantee add-after-delete semantics
        action.effects.sort(key=lambda x: int(x.literal.negated), reverse=True)
        print(len(action.effects), file=output)
        for eff in action.effects:
            assert isinstance(eff, pddl.Effect)
            if eff.parameters:
                raise NotImplementedError("Your task has an universal effect. "
                                          "These are not supported.")
            print_literal(eff.literal, output, parameter_index, object_index,
                          predicate_index, fresh_var_names)
            print_condition(eff.condition, parameter_index, object_index,
                            predicate_index, output)


def print_axiom_schemas(output, task, object_index, predicate_index, type_index):
    # Axioms schemas are defined as follow
    # - First, a canary and the number of axiom schemas
    # - Then a list of axiom schemas (with increasing axiom layer), each one having
    #    - axiom layer
    #    - number of axiom parameters
    #    - number of external parameters
    # - Then we list all parameters, one in each line, containing
    #    - parameter name
    #    - parameter index
    #    - index of the parameter type
    # - Next, we output the head (one line) with attributes
    #    - predicate name
    #    - predicate index
    #    - number 1 (stating that it is not negated)
    #    - number of predicate arguments
    #    - list of pairs in the format (O, i), where O is 'c' if it is a
    #      constant, O is 'p' if it is a parameter, and O is 'f' if it is a fresh variable.
    #      In the case it is a constant, 'i' is its object index; otherwise it is the variable index.
    # - We then print the number of literals of the axiom schema body, followed
    #   by all literals (one per line) with the following attributes:
    #    - predicate name
    #    - predicate index
    #    - boolean variable saying if its negated or not
    #    - number of predicate arguments
    #    - list of pairs in the format (O, i), where O is 'c' if it is a
    #      constant and 'p' if it is a parameter. In the case it is a constant, 'i'
    #      is its object index; otherwise it is the parameter index
    task.axioms = [ax for ax in task.axioms if not isinstance(ax.condition,
                                                              pddl.Falsity)]
    task.axioms = sorted(task.axioms, key=lambda x: x.layer)
    print("AXIOMS %d" % len(task.axioms), file=output)
    for axiom in task.axioms:
        print(axiom.layer, len(list(axiom.parameters)),
              axiom.num_external_parameters, file=output)
        parameter_index = print_parameters_and_get_index(axiom.parameters,
                                                         type_index, output)
        head = pddl.Atom(axiom.name, [p.name for p in axiom.parameters[:axiom.num_external_parameters]])
        print_literal(head, output, parameter_index, object_index,
                      predicate_index)
        
        print_condition(axiom.condition, parameter_index, object_index,
                        predicate_index, output)


def print_rules(output, title, rules, object_index, predicate_index):
    # Rules mirror datalog::DisjunctiveExistentialRule. Two sections, both
    # always printed ("<title> 0" without an ontology): LOWERBOUND-RULES
    # (task.lowerbound_rules) and UPPERBOUND-RULES (task.upperbound_rules).
    # - Canary (title) and number of rules
    # - Per rule, a line with
    #    - number of effect atoms, i.e. the rule's head (0: bottom)
    #    - number of body atoms
    #    - number of variables
    # - One line per effect atom, then per body atom, as action preconditions:
    #    - predicate name
    #    - predicate index
    #    - negated (0/1)
    #    - number of arguments
    #    - pairs (O, i): O is 'c' for a constant (i: object index), 'p' for a
    # variable (i: variable index)
    # Variables: numbered per rule, 0 to n-1, by first occurrence, body first.
    # Effect-only variables are existential. Several effect atoms: a
    # disjunction without existential variables, a conjunction under the
    # existential otherwise (see rules.disjunctive_existential_rule).
    print("%s %d" % (title, len(rules)), file=output)
    for rule in rules:
        variable_index = {}
        for atom in rule.body + rule.effect:
            for x in atom.args:
                if is_variable(x) and x not in variable_index:
                    variable_index[x] = len(variable_index)
        print(len(rule.effect), len(rule.body), len(variable_index), file=output)
        for atom in rule.effect + rule.body:
            if atom.predicate not in predicate_index:
                raise ValueError(
                    "Rule predicate %r is not a declared predicate: %s"
                    % (atom.predicate, format_rule(rule))
                )
            args_list = []
            for x in atom.args:
                if is_variable(x):
                    args_list += ["p", str(variable_index[x])]
                elif x in object_index:
                    args_list += ["c", str(object_index[x])]
                else:
                    raise ValueError(
                        "Rule constant %r is not an object of the task: %s"
                        % (x, format_rule(rule))
                    )
            print(
                atom.predicate,
                predicate_index[atom.predicate],
                int(atom.negated),
                len(atom.args),
                " ".join(args_list),
                file=output,
            )


def print_complements(output, complements, predicate_index):
    # The fresh complement concepts the lowerbound rules use (see
    # ontology._kept_complements), always printed ("LOWERBOUND-COMPLEMENTS 0"
    # without an ontology):
    # - Canary and the number N of complements
    # - N lines with the complement's name and index, then the name and
    # index of the concept it complements
    print("LOWERBOUND-COMPLEMENTS %d" % len(complements), file=output)
    for complement, concept in complements:
        print(
            complement,
            predicate_index[complement],
            concept,
            predicate_index[concept],
            file=output,
        )


def print_ontology(output, konclude_ontology, predicate_index):
    # The ontology for the search's Konclude reasoner (see
    # ontology.write_functional_ontology): "ONTOLOGY 0" without one, else
    # - "ONTOLOGY 1"
    # - the path of the ontology file in OWL functional syntax, on a line of
    # its own
    # - the IRI prefix of the task's objects (an object's IRI is the prefix
    # followed by its name)
    # - "VOCABULARY" and the number N of predicates that are ontology classes
    # (unary) or object properties (binary), followed by N lines with the
    # predicate name, its index and its IRI
    if konclude_ontology is None:
        print("ONTOLOGY 0", file=output)
        return
    path, object_iri_prefix, predicate_iris = konclude_ontology
    vocabulary = sorted(
        (predicate_index[name], name, iri)
        for name, iri in predicate_iris.items()
        if name in predicate_index
    )
    print("ONTOLOGY 1", file=output)
    print(path, file=output)
    print(object_iri_prefix, file=output)
    print("VOCABULARY %d" % len(vocabulary), file=output)
    for index, name, iri in vocabulary:
        print(name, index, iri, file=output)


def print_konclude_queries(output, mkos, object_index, predicate_index):
    # The SPARQL query of each mko of the action preconditions and the goal
    # (an atom flagged mko), translated once, for the search's Konclude
    # reasoner (see ontology.konclude_queries and queries.sparql), always
    # printed ("KONCLUDE-QUERIES 0" without an ontology; with one, also
    # without an ONTOLOGY section, i.e. without --konclude-ontology-file).
    # An mko without a translation isn't listed.
    # - Canary and the number N of queries
    # - Per query, a line with either
    #    - "KONCLUDE-QUERY", the name and index of a QUERY<i> predicate, and
    # its arity: the query of every QUERY<i> atom, whose argument j is the
    # answer variable x<j>
    #    - or "KONCLUDE-MKO" and an atom, as an action precondition: predicate
    # name and index, number of arguments, then pairs (O, i): O is 'c' for a
    # constant (i: its object index), 'p' for a variable (i: its number, by
    # first occurrence). The query of every atom flagged mko that is the same
    # up to the names of its variables; its variable i is the answer variable
    # x<i>
    #  followed by
    #    - the number K of answer variables, then the K answer variables
    # (without "?")
    #    - the number D of its conjunctive queries (its answers are the union
    # of theirs)
    # - Per conjunctive query, a line with the number C of its connected
    # components (its answers are the product of theirs), then C lines, each a
    # SPARQL query of one component: a SELECT of its answer variables, or an
    # ASK if it has none (it keeps the product if entailed, empties it
    # otherwise)
    entries = []
    if mkos is not None:
        for name, query in mkos.query_entries():
            arity = len(query[0])
            entries.append(
                ([ontology.KONCLUDE_QUERY, name, predicate_index[name], arity], query)
            )
        for (predicate, args), query in mkos.mko_entries():
            args_list = []
            for x in args:
                if is_variable(x):
                    args_list += ["p", x[len("?x"):]]
                else:
                    args_list += ["c", str(object_index[x])]
            entries.append(
                (
                    [ontology.KONCLUDE_MKO, predicate, predicate_index[predicate], len(args)]
                    + args_list,
                    query,
                )
            )
    print("KONCLUDE-QUERIES %d" % len(entries), file=output)
    for head, (variables, cqs) in entries:
        print(*head, len(variables), *variables, len(cqs), file=output)
        for components in cqs:
            print(len(components), file=output)
            for sparql in components:
                print(sparql, file=output)


def print_goal(output, task, atom_index, object_index, predicate_index):
    # Print canary and the number of atoms in the goal, the output of each
    # individual goal atom depends on the representation we are using. See below
    if isinstance(task.goal, pddl.Conjunction):
        goal_list = task.goal.parts
    else:
        goal_list = [task.goal]
    print("GOAL %d" % len(goal_list), file=output)
    for index, atom in enumerate(goal_list):
        if options.ground_state_representation:
            # If we use ground state representation, we simply output the
            # atom name, followed by its atom index, whether it is negated
            # or not in the goal, and its mko flag.
            print(atom, atom_index[str(atom)], int(atom.negated),
                  int(atom.mko), file=output)
        else:
            # If we use sparse state representation, we output the atom name,
            # its predicate index, a boolean flag indicating whether it is
            # negated in the goal condition or not, the number of arguments
            # in the predicate, the indices of the objects instantiating
            # the arguments, and its mko flag (as for action preconditions).
            print(atom, predicate_index[atom.predicate], int(atom.negated),
                  len(atom.args),
                  ' '.join(str(object_index[o]) for o in atom.args),
                  int(atom.mko),
                  file=output)


def print_initial_state(output, task, atom_index, object_index, predicate_index):
    # Print canary and the number N of ground atoms in the initial
    # state. It is followed by a list of N lines, where each line has the name
    # of the atom, its index, the index of its predicate, a boolean number
    # indicating whether it is negated in the initial state, the number of
    # args, and the index of its objects.
    # This function also updates atom_index structure.
    # It should be possible to identify the static predicates from this
    # information in the planner.
    #   As a preprocess, we are removing function from the initial state
    # for now.
    new_s0 = []
    for a in task.init:
        if isinstance(a, pddl.conditions.Atom):
            new_s0.append(a)
    task.init = sorted(new_s0)
    print("INITIAL-STATE %d" % len(task.init), file=output)
    for index, atom in enumerate(task.init):
        atom_index[str(atom)] = index
        # TODO what to do with functions?
        if isinstance(atom, pddl.Assign):
            continue
        print(atom, '%d %d %d %d' % (
            index, predicate_index[atom.predicate], atom.negated,
            len(atom.args)),
              ' '.join(str(object_index[o]) for o in atom.args),
              file=output)


def print_objects(output, task, object_index, type_index, types_dict):
    # Print a canary and the number of objects, followed by a list of
    # objects. Also updates object_index strucutre
    # Each object has a name, an index, and the number of
    # types/supertypes.  It is then followed by a line containing every
    # supertype and type that the object belongs to.
    print("OBJECTS %d" % len(task.objects), file=output)
    for index, obj in enumerate(task.objects):
        object_index[obj.name] = index
        print('%s %d %d' % (obj.name, index, len(types_dict[obj.type_name])),
              end=' ', file=output)
        print(' '.join(str(type_index[t]) for t in sorted(types_dict[obj.type_name])),
              file=output)


def print_predicates(output, task, predicate_index, type_index):
    # Print canary and number of predicates, followed by list of
    # predicates. Also updated predicate_index structure.
    # Each predicate number is followed by:
    #      - J, its predicate index,
    #      - N, its arity and then N numbers,
    #      - S, a boolean value indicating if the predicate is static or not
    #      - (if it is not static) a sequence of N type indices,
    # corresponding to the indices of the predicate arguments
    print("PREDICATES %d" % len(task.predicates), file=output)
    for index, p in enumerate(task.predicates):
        predicate_index[p.name] = index
        print("%s %d %d %d" % (p.name, index, len(p.arguments), p.static), file=output)
        if not p.static:
            # If p is fluent, then we care about the types of its parameters
            args = []
            # Assertion catches predicates with 'either'
            for arg in p.arguments:
                try:
                    assert (not isinstance(arg.type_name, list))
                except AssertionError:
                    raise NotImplementedError("Your task probably has an "
                                              "'either'-typed predicate, "
                                              "which is not implemented.")
                args.append(str(type_index[arg.type_name]))
            print(' '.join(args), file=output)
        else:
            # If it is static, we can assume that all its parameters are of
            # type object, since we cannot generate new atoms of this predicate
            # we cannot mess up it with static predicates. (Assuming everything
            # done before is correct.
            print(' '.join(str(type_index['object']) for arg in p.arguments),
                  file=output)


def print_types(output, task, type_index):
    #  Print canary and number of types, followed by type names and their
    #  type indexes. Also update type_index structure
    print("TYPES %d" % len(task.types), file=output)
    for index, t in enumerate(task.types):
        type_index[t.name] = index
        print("%s %d" % (t.name, index), file=output)


def print_names_and_representation(output, domain, inst):
    # Print domain and instance names and which kind of state
    # representation we are using.
    print("{} {}".format(domain, inst), file=output)
    if options.ground_state_representation:
        print("GROUND-REPRESENTATION", file=output)
    else:
        print("SPARSE-REPRESENTATION", file=output)


def get_types_dict(g):
    types_dict = defaultdict(set)
    for current_type in g.types:
        t_name = current_type.name
        types_dict[t_name].add(t_name)
        while t_name != 'object':
            t_name = g.edges[t_name]
            types_dict[current_type.name].add(t_name)
    return types_dict


def get_initial_state_size(static_pred, task):
    initial_state_size = 0
    for atom in task.init:
        if isinstance(atom, pddl.Assign):
            continue
        if atom.predicate not in static_pred:
            initial_state_size += 1
    print("Initial state size: %d" % initial_state_size)


def remove_static_predicates_from_goal(task, static_pred):
    parts = []
    removed = 0
    if isinstance(task.goal, pddl.conditions.Atom) or \
       isinstance(task.goal, pddl.Atom) or \
       isinstance(task.goal, pddl.NegatedAtom):
        if task.goal.mko or task.goal.predicate not in static_pred:
            return
        else:
            removed += 1
    for g in task.goal.parts:
        if isinstance(g, pddl.MinimalKnowledgeOperator) or g.mko or \
           g.predicate not in static_pred:
            parts.append(g)
        else:
            removed += 1
    if removed > 0:
        print("Removing satisfied static predicates from the goal.",
              file=native_stdout)

    if len(parts) == 0:
        print ("Trivially solvable task.", file=native_stdout)
        output_trivially_solvable_task()
        sys.exit(0)
    task.goal = pddl.Conjunction(parts)


def is_trivially_unsolvable(task, static_pred):
    """
    Check if static information in the goal is satisfied already in the initial
    state. If it is not, then it can never be and hence the task is unsolvable.
    """
    def violated_in_initial_state(init, g):
        if g.negated:
            if g.negate() in init:
                print("Unsolvable task: Goal has a static predicate that is "
                      "not satisfied in the initial state of the task!",
                      file=native_stdout)
                return True
        else:
            if g not in init:
                print("Unsolvable task: Goal has a static predicate that is "
                      "not satisfied in the initial state of the task!",
                      file=native_stdout)
                return True

    if isinstance(task.goal, pddl.Atom):
        if task.goal.predicate in static_pred and violated_in_initial_state(task.init, task.goal):
            return True
    for g in task.goal.parts:
        if isinstance(g, pddl.Atom):
            if g.predicate in static_pred and violated_in_initial_state(task.init, g):
                # It is a static info, so it's truth value should be correct
                # in the initial state
                return True
    return False


def remove_functions_from_initial_state(task):
    new_init = []
    for i in task.init:
        if not isinstance(i, pddl.Assign):
            new_init.append(i)
    for i in new_init:
        assert (isinstance(i, pddl.Atom))
    task.init = new_init


def output_trivially_solvable_task():
    dummy_task = """ dummy dummy.pddl
    SPARSE-REPRESENTATION
    TYPES 0
    PREDICATES 1
    dummy 0 0 0

    OBJECTS 0

    INITIAL-STATE 1
    dummy() 0 0 0 0
    GOAL 1
    dummy() 0 0 0 0
    ACTION-SCHEMAS 0
    AXIOMS 0
    LOWERBOUND-RULES 0
    LOWERBOUND-COMPLEMENTS 0
    UPPERBOUND-RULES 0
    ONTOLOGY 0
    KONCLUDE-QUERIES 0"""
    print("Printing a trivially solvable task.", file=native_stdout)
    print(dummy_task)
    return


def output_trivially_unsolvable_task():
    dummy_task = """ dummy dummy.pddl
    SPARSE-REPRESENTATION
    TYPES 0
    PREDICATES 1
    dummy 0 0 0

    OBJECTS 0

    INITIAL-STATE 0
    GOAL 1
    dummy() 0 0 0 0
    ACTION-SCHEMAS 0
    AXIOMS 0
    LOWERBOUND-RULES 0
    LOWERBOUND-COMPLEMENTS 0
    UPPERBOUND-RULES 0
    ONTOLOGY 0
    KONCLUDE-QUERIES 0"""
    print("Printing a trivially unsolvable task.", file=native_stdout)
    print(dummy_task)
    return


def handle_sigxcpu(signum, stackframe):
    print()
    print("Translator hit the time limit")
    # sys.exit() is not safe to be called from within signal
    # handlers, but
    # os._exit() is.
    os._exit(TRANSLATE_OUT_OF_TIME)


if __name__ == "__main__":
    try:
        signal.signal(signal.SIGXCPU, handle_sigxcpu)
    except AttributeError:
        print("Warning! SIGXCPU is not available on your platform. "
              "This means that the planner cannot be gracefully "
              "terminated "
              "when using a time limit, which, however, is probably "
              "supported on your platform anyway.")
    try:
        # Reserve about 10 MB (in Python 2) of emergency memory.
        # https://stackoverflow.com/questions/19469608/
        emergency_memory = "x" * 10 ** 7
        main()
    except MemoryError:
        emergency_memory = ""
        print()
        print("Translator ran out of memory, traceback:")
        print("=" * 79)
        traceback.print_exc(file=sys.stdout)
        print("=" * 79)
        sys.exit(TRANSLATE_OUT_OF_MEMORY)
