#ifndef SEARCH_QUERY_H
#define SEARCH_QUERY_H

#include "../atom.h"
#include "../structures.h"
#include "table.h"

#include <vector>
#include <utility>

class DBState;

class Query {
public:
    Query(const std::vector<Atom> &atoms,
        const std::vector<Atom> &equality_atoms,
        const std::vector<bool> &nullary_positive_atoms,
        const std::vector<bool> &nullary_negated_atoms,
        int num_vars,
        const std::vector<int> &output_vars,
        const std::vector<Relation> &static_relations);

    Query(const std::vector<Atom> &atoms,
        const std::vector<Atom> &equality_atoms,
        int num_vars,
        const std::vector<int> &output_vars,
        const std::vector<Relation> &static_relations
    ) : Query(atoms, equality_atoms, {}, {}, num_vars, output_vars, static_relations) {}

    Query(const std::vector<Atom> &atoms,
        int num_vars,
        const std::vector<int> &output_vars,
        const std::vector<Relation> &static_relations
    ) : Query(atoms, {}, {}, {}, num_vars, output_vars, static_relations) {}

    Table evaluate(const DBState &s) const {
        return evaluate(s, s);
    }

    // compute certain answers
    Table evaluate_lower(const DBState &lower, const DBState &upper) const {
        return evaluate(lower, upper);
    }

    // compute possible answers
    Table evaluate_upper(const DBState &lower, const DBState &upper) const {
        return evaluate(upper, lower);
    }

private:

    struct SelectionPattern {
        int predicate_idx;
        std::vector<std::pair<int, int>> const_checks;  // (position, object index)
        std::vector<std::pair<int, int>> eq_checks;     // (position, first occurrence of same var)
        std::vector<int> project;                       // first position of each var
        std::vector<int> vars;                          // final variable indices (joined into step_vars)
    };

    struct JoinAtom {
        bool is_static;
        Table precompiled;         // if static: precompiled table
        SelectionPattern pattern;  // if not static: pattern for select_tuples
    };

    struct FilterAtom {
        int predicate_idx;
        bool negated;
        bool is_static;
        int step = -1;        // step in the join program at which the filter becomes applicable (before projection)
        std::vector<int> arg_map;  // per position:
                                   //  for variables, stores the source column (>= 0) in the joined table at `step` (before projection)
                                   //  for constants with index c, stores -c-1
    };

    struct GroundFilter {
        int predicate_idx;
        bool negated;
        GroundAtom tuple;
    };

    // Whether the query is statically unsatisfiable
    bool statically_unsatisfiable = false;

    // positive query atoms that contribute new variables to the join, static or not
    std::vector<JoinAtom> join_atoms;

    // all ground atoms (except nullary), only non-static
    // (static ground atoms are removed by precompilation)
    std::vector<GroundFilter> ground_atoms;

    // indicators for nullary atoms, of the form (predicate_idx, negated)
    std::vector<std::pair<int, bool>> nullary_atoms;

    // all filter atoms (except nullary or =), static or not, negation is assumed to be safe
    // this also includes positive atoms whose variables are already covered by the join_atoms
    std::vector<FilterAtom> filter_atoms;

    // =-atoms (non-ground), which are filtered separately
    // ground =-atoms are removed by precompilation
    std::vector<FilterAtom> eq_filters;

    // the total number of variables in the query (from 0 to num_vars-1)
    int num_vars;

    // column layout of all intermediate joined+projected tables, indexed by step
    std::vector<std::vector<int>> step_vars;

    // for each column of the projected table, its position in the joined table, indexed by step
    std::vector<std::vector<int>> kept_cols;

    // whether a projection step drops a variable, which may require deduplication
    std::vector<bool> step_deduplicate;

    // a reference to the static relations, used for filtering
    const std::vector<Relation> *static_relations = nullptr;

    std::vector<int> add_atoms(const std::vector<Atom> &atoms);

    void add_equality_atom(const Atom &atom);

    void add_nullary_atoms(const std::vector<bool> &nullary_positive_atoms,
        const std::vector<bool> &nullary_negated_atoms);

    static void update_filter_steps(std::vector<FilterAtom> &atoms,
        const std::vector<int> &first_step);
    
    std::vector<int> find_last_uses(const std::vector<int> &output_vars) const;

    std::vector<std::vector<int>> simulate_joins_and_projections(
        const std::vector<int> &first_step, const std::vector<int> &last_step,
        const std::vector<int> &output_vars);

    static void update_filter_arg_maps(std::vector<FilterAtom> &atoms,
        const std::vector<std::vector<int>> &joined_vars);

    static SelectionPattern compile_selection_pattern(const Atom &a);

    static Table select_project_where(const Relation &rel, const SelectionPattern &pattern);

    static Table::tuple_t select_project(const Table::tuple_t &tuple, const std::vector<int> &cols);

    static void select_project(std::vector<Table::tuple_t> &tuples, const std::vector<int> &cols, bool deduplicate);

    static JoinAtom compile_join_atom(const SelectionPattern &pattern, const Relation &rel);

    static FilterAtom compile_filter_atom(const Atom &atom, const Relation &rel);

    static GroundFilter compile_ground_filter_atom(const Atom &atom);

    static bool static_ground_atom_violated(const Atom &atom, const Relation &rel);

    static bool ground_eq_atom_violated(const Atom &atom);

    // TODO: for semi-naive evaluation, add a "Delta" argument
    // Evaluate the query. Instantiations of positive atoms must be present in `pos`,
    // instantiations of negative atoms must be absent from `neg`.
    Table evaluate(const DBState &pos, const DBState &neg) const;

    template <class Pred>
    static void discard_tuples(std::vector<Table::tuple_t> &v, Pred p);

    void filter(Table &working_table, int join_step, const std::vector<Relation> &pos, const std::vector<Relation> &neg) const;

    void filter_eq(Table &working_table, int join_step) const;
};

#endif //SEARCH_QUERY_H
