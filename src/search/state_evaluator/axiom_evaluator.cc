
#include "axiom_evaluator.h"

#include "../states/state.h"
#include "../task.h"

using namespace std;

AxiomEvaluator::AxiomEvaluator(const Task &task) {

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

void AxiomEvaluator::apply(StateBounds &bounds) const {
#ifndef NDEBUG
    // derived predicates should be empty at this point
    for (const Atom &head : axiom_heads) {
        if (head.get_arguments().size() == 0) {
            assert(!bounds.lower.get_nullary_atoms()[head.get_predicate_symbol_idx()]);
            assert(!bounds.upper().get_nullary_atoms()[head.get_predicate_symbol_idx()]);
        } else {
            assert(bounds.lower.get_tuples_of_relation(head.get_predicate_symbol_idx()).empty());
            assert(bounds.upper().get_tuples_of_relation(head.get_predicate_symbol_idx()).empty());
        }
    }
#endif

    for (size_t i = 0; i < axiom_queries.size(); ++i) {
        // assume that axioms are acyclic and already ordered correctly
        apply_axiom(i, bounds);
    }
}

void AxiomEvaluator::apply_axiom(size_t axiom_idx, StateBounds &bounds) const {

    const Query &q = axiom_queries[axiom_idx];
    const Atom &head = axiom_heads[axiom_idx];
    Table lower_instantiations = q.evaluate_lower(bounds.lower, bounds.upper());
    update(bounds.lower, head, lower_instantiations);
    if (bounds.has_gap()) {
        Table upper_instantiations = q.evaluate_upper(bounds.lower, bounds.upper());
        update(bounds.upper(), head, upper_instantiations);
    }
}

void AxiomEvaluator::update(DBState &state, const Atom &head, const Table &instantiations) const {

    int pred_idx = head.get_predicate_symbol_idx();

    if (head.get_arguments().size() == 0) {
        if (instantiations.tuples.size() > 0) {
            state.set_nullary_atom(pred_idx, true);
        }
    } else { // non-nullary head atom
        for (const GroundAtom &tuple : instantiations.tuples) {
            state.insert_tuple_in_relation(tuple, pred_idx);
        }
    }
}
