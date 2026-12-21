
#include "query.h"
#include "hash_join.h"
#include "../utils/collections.h"
#include "../parallel_hashmap/phmap.h"
#include "../states/state.h"

#include <algorithm>
#include <unordered_set>
#include <cassert>

using namespace std;

Query::Query(const vector<Atom> &atoms,
    const vector<Atom> &equality_atoms,
    const vector<bool> &nullary_positive_atoms,
    const vector<bool> &nullary_negated_atoms,
    int num_vars,
    const vector<int> &output_vars,
    const vector<Relation> &static_rel)
    : num_vars(num_vars),
      static_relations(&static_rel)
{

#ifndef NDEBUG
    for (int var : output_vars) {
        assert(var < num_vars);
    }
#endif

    add_nullary_atoms(nullary_positive_atoms, nullary_negated_atoms);

    for (const Atom &atom : equality_atoms) {
        add_equality_atom(atom);
        if (statically_unsatisfiable) {
            return;
        }
    }

    // add all other atoms to the correct lists and record the step at which each variable is introduced
    vector<int> first_step = add_atoms(atoms);
    if (statically_unsatisfiable) {
        return;
    }

    // update the step for every filter atom, based on the first_step of their variables
    update_filter_steps(filter_atoms, first_step);
    update_filter_steps(eq_filters, first_step);

    // find the step at which each variable is last used (in join_atoms, filter_atoms, eq_filters, output_vars)
    vector<int> last_step = find_last_uses(output_vars);

    for (int var = 0; var < num_vars; ++var) {
        assert(first_step[var] >= 0);
        assert(first_step[var] <= last_step[var]);
    }

    // simulate the join and projection steps to populate step_vars and kept_cols
    vector<vector<int>> joined_vars = simulate_joins_and_projections(first_step, last_step, output_vars);

    // update the arg_map of every filter to use columns (in the joined table) instead of variables
    update_filter_arg_maps(filter_atoms, joined_vars);
    update_filter_arg_maps(eq_filters, joined_vars);
}

vector<int> Query::add_atoms(const vector<Atom> &atoms) {

    int step = 0;
    vector<int> first_step(num_vars, -1);  // step at which each variable is added
    for (const Atom &atom : atoms) {
        // equality atom
        if (atom.get_name() == "=") {
            add_equality_atom(atom);
            if (statically_unsatisfiable) {
                return first_step;
            }
            continue;
        }

        // nullary atom
        if (atom.get_arguments().size() == 0) {
            nullary_atoms.emplace_back(atom.get_predicate_symbol_idx(), atom.is_negated());
            continue;
        }

        // non-nullary, non-equality atom
        const Relation &rel = (*static_relations)[atom.get_predicate_symbol_idx()];
        bool ground = true;
        for (const Argument &arg : atom.get_arguments()) {
            if (!arg.is_constant()) {
                ground = false;
                break;
            }
        }
        if (ground) {
            if (!rel.tuples.empty()) {
                // static ground atom
                if (static_ground_atom_violated(atom, rel)) {
                    statically_unsatisfiable = true;
                    return first_step;
                } else {
                    // if it is satisfied, do nothing (just discard the atom)
                }
            } else {
                // non-static ground atom are special filter atoms that are checked
                // before computing any joins
                ground_atoms.push_back(compile_ground_filter_atom(atom));
            }
            continue;
        }

        // non-ground atom
        if (atom.is_negated()) {
            // all negated atoms are filter atoms
            filter_atoms.push_back(compile_filter_atom(atom, rel));
            continue;
        }

        // positive, non-ground atom: continue building join/filter_atoms and first_step
        SelectionPattern pattern = compile_selection_pattern(atom);
        bool new_vars = false;
        for (int var : pattern.vars) {
            assert(0 <= var && var < num_vars);
            if (first_step[var] == -1) {
                first_step[var] = step;
                new_vars = true;
            }
        }
        if (new_vars) {
            // atom contributes at least one new variable
            JoinAtom join_atom = compile_join_atom(pattern, rel);
            if (join_atom.is_static && join_atom.precompiled.tuples.empty()) {
                statically_unsatisfiable = true;
                return first_step;
            }
            join_atoms.push_back(join_atom);
            ++step;
        } else {
            // atom is used as a filter over the existing variables
            // TODO: taking into account type information of all atoms, we could maybe
            // avoid using most type@... atoms as filters here (just discard them)
            filter_atoms.push_back(compile_filter_atom(atom, rel));
        }
    }

    return first_step;
}

void Query::add_equality_atom(const Atom &atom) {
    const vector<Argument> &args = atom.get_arguments();
    assert(args.size() == 2);
    if (args[0].is_constant() && args[1].is_constant()) {
        // ground equality atom
        if (ground_eq_atom_violated(atom)) {
            statically_unsatisfiable = true;
            return;
        } // if it is satisfied, discard the atom
    } else {
        // non-ground equality atoms are always (static) filter atoms
        eq_filters.push_back(
            compile_filter_atom(atom, (*static_relations)[atom.get_predicate_symbol_idx()]));
    }
}

void Query::add_nullary_atoms(const vector<bool> &nullary_positive_atoms,
    const vector<bool> &nullary_negated_atoms)
{
    // Nullary atoms could be static, because the translator does not eliminate them.
    // Here, we have to treat them as non-static, because they are not present in static_relations
    // (nor in task.get_static_info()).
    // TODO: fix this in the translator and parser
    for (size_t i = 0; i < nullary_positive_atoms.size(); ++i) {
        if (nullary_positive_atoms[i]) {
            nullary_atoms.emplace_back(i, false);
        }
        if (nullary_negated_atoms[i]) {
            nullary_atoms.emplace_back(i, true);
        }
    }
}

void Query::update_filter_steps(vector<FilterAtom> &atoms, const vector<int> &first_step) {
    for (FilterAtom &atom : atoms) {
        for (size_t i = 0; i < atom.arg_map.size(); i++) {
            int var = atom.arg_map[i];
            if (var >= 0) {
                assert(var < first_step.size());
                assert(first_step[var] >= 0);
                if (atom.step < first_step[var]) {
                    // the atom's step is the first step at which all its variables are in
                    // the joined table -> maximum over the variables' first_steps
                    atom.step = first_step[var];
                }
            }
        }
    }
}

vector<int> Query::find_last_uses(const vector<int> &output_vars) const {
    vector<int> last_step(num_vars, -1);
    for (size_t step = 0; step < join_atoms.size(); ++step) {
        for (int var : join_atoms[step].pattern.vars) {
            last_step[var] = step;
        }
    }
    for (const FilterAtom &filter : filter_atoms) {
        for (int term : filter.arg_map) {
            if (term >= 0) {
                if (last_step[term] < filter.step) {
                    last_step[term] = filter.step;
                }
            }
        }
    }
    for (const FilterAtom &filter : eq_filters) {
        for (int term : filter.arg_map) {
            if (term >= 0) {
                if (last_step[term] < filter.step) {
                    last_step[term] = filter.step;
                }
            }
        }
    }
    for (int var : output_vars) {
        // never drop output variables
        last_step[var] = join_atoms.size();
    }
    return last_step;
}

vector<vector<int>> Query::simulate_joins_and_projections(
    const vector<int> &first_step, const vector<int> &last_step,
    const vector<int> &output_vars)
{
    vector<vector<int>> joined_vars;
    int n = join_atoms.size();
    for (int step = 0; step < n; ++step) {
        // compute joined_vars[step]
        if (step == 0) {
            // initially, there are no variables
            joined_vars.push_back({});
        } else {
            // initialize join vars with the result of the previous step
            joined_vars.push_back(step_vars[step-1]);
        }
        for (int var : join_atoms[step].pattern.vars) {
            if (first_step[var] == step) {
                joined_vars[step].push_back(var);
            } else {
                assert(utils::contains(step_vars[step-1], var));
            }
        }

        if (step < n-1) {
            // compute kept_cols[step]
            kept_cols.push_back({});
            for (size_t col = 0; col < joined_vars[step].size(); ++col) {
                if (last_step[joined_vars[step][col]] > step) {
                    kept_cols[step].push_back(col);
                }
            }

            // compute step_vars[step] (after projection)
            step_vars.push_back({});
            for (int col : kept_cols[step]) {
                step_vars[step].push_back(joined_vars[step][col]);
            }

            step_deduplicate.push_back(step_vars[step].size() < joined_vars[step].size());
        } else {
            // for step == n-1, we need to ensure that step_vars == output_vars
            vector<bool> used_cols(joined_vars[step].size(), false);
            kept_cols.push_back({});
            for (int var: output_vars) {
                int col = utils::index_of(joined_vars[step], var);
                assert(col != -1);
                used_cols[col] = true;
                kept_cols[step].push_back(col);
            }

            step_vars.push_back(output_vars);

            step_deduplicate.push_back(false);
            for (bool used : used_cols) {
                if (!used) {
                    step_deduplicate[step] = true;
                }
            }
        }
    }
    return joined_vars;
}

void Query::update_filter_arg_maps(vector<FilterAtom> &atoms,
    const vector<vector<int>> &joined_vars)
{
    for (FilterAtom &atom : atoms) {
        for (size_t i = 0; i < atom.arg_map.size(); i++) {
            int var = atom.arg_map[i];
            if (var >= 0) {
                // if the argument is a variable, point instead to the column it comes from
                int var_idx = utils::index_of(joined_vars[atom.step], var);
                assert(var_idx != -1);
                atom.arg_map[i] = var_idx;
            }
        }
    }
}

Query::SelectionPattern Query::compile_selection_pattern(const Atom &a) {
    SelectionPattern pattern;
    pattern.predicate_idx = a.get_predicate_symbol_idx();
    const vector<Argument> &args = a.get_arguments();
    for (size_t pos = 0; pos < args.size(); ++pos) {
        const Argument &arg = args[pos];
        if (arg.is_constant()) {
            pattern.const_checks.emplace_back(pos, arg.get_index());
            continue;
        }
        auto it = find(pattern.vars.begin(), pattern.vars.end(), arg.get_index());
        if (it == pattern.vars.end()) {
            // new variable
            pattern.vars.push_back(arg.get_index());
            pattern.project.push_back(pos);
        } else {
            // duplicate variable
            pattern.eq_checks.emplace_back(pos, pattern.project[it - pattern.vars.begin()]);
        }
    }
    return pattern;
}

Table Query::select_project_where(const Relation &rel, const SelectionPattern &pattern) {
    Table table;
    table.tuple_index = pattern.vars;
    for (const GroundAtom &t : rel.tuples) {
        bool ok = true;

        for (auto [pos, obj] : pattern.const_checks) {
            if (t[pos] != obj) {
                ok = false;
                break;
            }
        }
        if (!ok) continue;

        for (auto [pos, first] : pattern.eq_checks) {
            if (t[pos] != t[first]) {
                ok = false;
                break;
            }
        }
        if (!ok) continue;
    
        table.tuples.push_back(select_project(t, pattern.project));
    }
    return table;
}

Table::tuple_t Query::select_project(const Table::tuple_t &tuple, const vector<int> &cols) {
    Table::tuple_t projected_tuple;
    projected_tuple.reserve(cols.size());
    for (int pos : cols) {
        projected_tuple.push_back(tuple[pos]);
    }
    return projected_tuple;
}

void Query::select_project(vector<Table::tuple_t> &tuples, const vector<int> &cols, bool deduplicate) {
    for (Table::tuple_t &tuple : tuples) {
        Table::tuple_t new_tuple = select_project(tuple, cols);
        tuple = std::move(new_tuple);
    }
    if (deduplicate) {
        phmap::flat_hash_set<Table::tuple_t, TupleHash> seen;
        seen.reserve(tuples.size());
        size_t unique_tuples = 0;
        for (size_t i = 0; i < tuples.size(); ++i) {
            if (seen.insert(tuples[i]).second) {
                if (i != unique_tuples) {
                    tuples[unique_tuples] = std::move(tuples[i]);
                }
                ++unique_tuples;
            }
        }
        tuples.erase(tuples.begin() + unique_tuples, tuples.end());
    }
}

Query::JoinAtom Query::compile_join_atom(const SelectionPattern &pattern, const Relation &rel) {
    JoinAtom compiled_atom;
    compiled_atom.pattern = pattern;
    compiled_atom.is_static = !rel.tuples.empty();
    if (compiled_atom.is_static) {
        compiled_atom.precompiled = select_project_where(rel, compiled_atom.pattern);
    }
    return compiled_atom;
}

Query::FilterAtom Query::compile_filter_atom(const Atom &atom, const Relation &rel) {
    FilterAtom compiled_filter;
    compiled_filter.predicate_idx = atom.get_predicate_symbol_idx();
    compiled_filter.negated = atom.is_negated();
    compiled_filter.is_static = !rel.tuples.empty();
    compiled_filter.arg_map.reserve(atom.get_arguments().size());
    for (const Argument &arg : atom.get_arguments()) {
        if (arg.is_constant()) {
            // constants get negative numbers, to distinguish them from variables
            compiled_filter.arg_map.push_back(-arg.get_index() - 1);
        } else {
            // at first, store the variable index in src
            // this will later be updated to the column index of the variable in tuple_idx,
            // once tuple_idx has been fully computed
            compiled_filter.arg_map.push_back(arg.get_index());
        }
    }
    return compiled_filter;
}

Query::GroundFilter Query::compile_ground_filter_atom(const Atom &atom) {
    GroundFilter compiled_filter;
    compiled_filter.predicate_idx = atom.get_predicate_symbol_idx();
    compiled_filter.negated = atom.is_negated();
    for (const Argument &arg : atom.get_arguments()) {
        compiled_filter.tuple.push_back(arg.get_index());
    }
    return compiled_filter;
}

bool Query::static_ground_atom_violated(const Atom &atom, const Relation &rel) {
    GroundAtom tuple;
    for (const Argument &arg : atom.get_arguments()) {
        tuple.push_back(arg.get_index());
    }
    bool found = (rel.tuples.find(tuple) != rel.tuples.end());
    return found == atom.is_negated(); // atom is not satisfied
}

bool Query::ground_eq_atom_violated(const Atom &atom) {
    bool equal = atom.get_arguments()[0].get_index() == atom.get_arguments()[1].get_index();
    return equal == atom.is_negated(); // atom is not satisfied
}

Table Query::evaluate(const DBState &pos, const DBState &neg) const {

    if (statically_unsatisfiable) {
        return Table::EMPTY_TABLE();
    }

    // for nullary atoms, stop early if they are violated
    for (const auto [predicate_idx, negated] : nullary_atoms) {
        bool present = !negated
            ? pos.get_nullary_atoms()[predicate_idx]
            : neg.get_nullary_atoms()[predicate_idx];
        if (present == negated) {
            return Table::EMPTY_TABLE();
        }
    }

    // handle ground atoms first via lookups to avoid joins with single-tuple relations
    // (these ground atoms cannot be static)
    for (const GroundFilter &filter : ground_atoms) {
        const auto &tuples = !filter.negated
            ? pos.get_relations()[filter.predicate_idx].tuples
            : neg.get_relations()[filter.predicate_idx].tuples;
        bool present = (tuples.find(filter.tuple) != tuples.end());
        if (present == filter.negated) {
            return Table::EMPTY_TABLE();
        }
    }

    if (join_atoms.size() == 0) {
        // special case: no join atoms (i.e., a ground query)
        // -> return "unit" table with a single, empty tuple (not empty table)
        Table unit;
        unit.tuples.emplace_back();
        return unit;
    }

    // quickly check if any of the relevant fluent tables is empty
    for (const JoinAtom &atom : join_atoms) {
        if (!atom.is_static && pos.get_relations()[atom.pattern.predicate_idx].tuples.empty()) {
            return Table::EMPTY_TABLE();
        }
    }

    Table working_table;
    for (size_t step = 0; step < join_atoms.size(); ++step) {
        const JoinAtom &atom = join_atoms[step];
        Table fluent; // owner of the current table if it is not static 
        const Table *table = &atom.precompiled;
        if (!atom.is_static) {
            fluent = select_project_where(pos.get_relations()[atom.pattern.predicate_idx], atom.pattern);
            table = &fluent;
        }
        if (table->tuples.empty()) {
            return Table::EMPTY_TABLE();
        }

        if (step == 0) {
            if (atom.is_static) {
                working_table = *table;
            } else {
                // avoids a copy operation if first atom is not static
                working_table = std::move(fluent);
            }
        } else {
            hash_join(working_table, *table);
        }
        filter_eq(working_table, step);
        filter(working_table, step, pos.get_relations(), neg.get_relations());

        if (working_table.tuples.empty()) {
            return Table::EMPTY_TABLE();
        }

#ifndef NDEBUG
        // check if the pre-computed table layout matches working_table
        for (size_t i = 0; i < kept_cols[step].size(); ++i) {
            assert(working_table.tuple_index[kept_cols[step][i]] == step_vars[step][i]);
        }
#endif

        if (working_table.tuple_index != step_vars[step]) {
            // project away unnecessary variables (every step)
            // rearrange the variables if necessary (last step)
            select_project(working_table.tuples, kept_cols[step], step_deduplicate[step]);
            working_table.tuple_index = step_vars[step];
        }
    }

    return working_table;
}

template <class Pred>
void Query::discard_tuples(vector<Table::tuple_t> &v, Pred p) {
    v.erase(std::remove_if(v.begin(), v.end(), p), v.end());
}

// TODO: join filter and filter_eq to do only one pass over working_table and apply all filters per tuple?
void Query::filter(Table &working_table, int step, const vector<Relation> &pos, const vector<Relation> &neg) const {
    for (const FilterAtom &filter : filter_atoms) {
        if (filter.step != step) {
            // the filter has already been applied or cannot be applied yet
            continue;
        }

        const vector<Relation> &relations = filter.is_static
            ? (*static_relations)
            : (!filter.negated ? pos : neg);
        const auto &tuples = relations[filter.predicate_idx].tuples;

        GroundAtom probe;
        probe.resize(filter.arg_map.size());
        discard_tuples(working_table.tuples,
            [&](const Table::tuple_t &t) {
                for (size_t i = 0; i < filter.arg_map.size(); ++i) {
                    if (filter.arg_map[i] >= 0) {
                        // variable -> look up corresponding column in working_table
                        probe[i] = t[filter.arg_map[i]];
                    } else {
                        // constant -> decode into positive constant index
                        probe[i] = -filter.arg_map[i] - 1;
                    }
                }
                bool present = (tuples.find(probe) != tuples.end());
                return present == filter.negated;
            }
        );
    }
}

void Query::filter_eq(Table &working_table, int step) const {
    for (const FilterAtom &filter : eq_filters) {
        if (filter.step != step) {
            // the filter has already been applied or cannot be applied yet
            continue;
        }

        // we can assume that the filter is not ground, since that case was handled during precompilation
        assert(filter.arg_map[0] >= 0 || filter.arg_map[1] >= 0);
        if (filter.arg_map[0] < 0 || filter.arg_map[1] < 0) {
            // one argument is a constant, the other a variable
            int const_idx = -1;
            int col_idx = -1;
            if (filter.arg_map[0] < 0) {
                const_idx = -filter.arg_map[0] - 1;
                col_idx = filter.arg_map[1];
            } else {
                const_idx = -filter.arg_map[1] - 1;
                col_idx = filter.arg_map[0];
            }
            discard_tuples(working_table.tuples,
                [&](const Table::tuple_t &t) {
                    bool equal = const_idx == t[col_idx];
                    return equal == filter.negated;
                }
            );
        } else {
            // both arguments are variables
            int col_idx1 = filter.arg_map[0];
            int col_idx2 = filter.arg_map[1];
            discard_tuples(working_table.tuples, 
                [&](const Table::tuple_t &t) {
                    bool equal = t[col_idx1] == t[col_idx2];
                    return equal == filter.negated;
                }
            );
        }
    }
}
