
#include "axiom_evaluator.h"

using namespace std;

AxiomEvaluator::AxiomEvaluator(const Task &task)
    : derived_predicates(task.get_derived_predicates()),
      is_derived(task.get_is_derived()) {

    axiom_queries.reserve(task.get_axiom_schemas().size());
    for (const AxiomSchema &a : task.get_axiom_schemas()) {
        vector<int> output_vars;
        for (const Argument &arg : a.get_head().get_arguments()) {
            // the translator should ensure that head atoms contain no constants
            assert(!arg.is_constant());
            output_vars.push_back(arg.get_index());
        }
        axiom_queries.emplace_back(
            a.get_body(),
            a.get_equality_condition(),
            a.get_parameters().size(),
            output_vars,
            task.get_static_info().get_relations()
        );
        axiom_heads.push_back(a.get_head());
    }
}

vector<Relation> AxiomEvaluator::copy_relations(const DBState &state) const {

    vector<Relation> new_relations;
    new_relations.reserve(state.get_relations().size());
    int pred = 0;
    for (const Relation &rel : state.get_relations()) {
        if (is_derived[pred]) {
            new_relations.emplace_back(pred, unordered_set<GroundAtom, TupleHash>{});
        } else {
            new_relations.push_back(rel);
        }
        ++pred;
    }
    return new_relations;
}

vector<bool> AxiomEvaluator::copy_nullary_atoms(const DBState &state) const {

    vector<bool> new_nullary_atoms(state.get_nullary_atoms());
    for (int pred : derived_predicates) {
        new_nullary_atoms[pred] = false;
    }
    return new_nullary_atoms;
}

void AxiomEvaluator::apply(DBState &state) const {

    for (size_t i = 0; i < axiom_queries.size(); ++i) {
        // assume that axioms are acyclic and already ordered correctly
        apply_axiom(i, state);
    }
}

void AxiomEvaluator::apply_axiom(size_t axiom_idx, DBState &state) const {

    const Query &q = axiom_queries[axiom_idx];
    const Atom &head = axiom_heads[axiom_idx];
    Table instantiations = q.evaluate(state.get_relations(), state.get_nullary_atoms());

    if (head.get_arguments().size() == 0) {
        if (instantiations.tuples.size() > 0) {
            state.set_nullary_atom(head.get_predicate_symbol_idx(), true);
        }
    } else { // non-nullary head atom
        for (const GroundAtom &tuple : instantiations.tuples) {
            state.insert_tuple_in_relation(tuple, head.get_predicate_symbol_idx());
        }
    }
}
