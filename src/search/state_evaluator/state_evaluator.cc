
#include "state_evaluator.h"

#include "../states/state.h"
#include "../task.h"

#include <cassert>

using namespace std;

StateEvaluator::StateEvaluator(const Task &task) :
    axiom_evaluator(task),
    derived_predicates(task.get_derived_predicates()),
    is_derived(task.get_is_derived())
{}

DBState StateEvaluator::fresh_copy(const DBState &state) const {

    vector<bool> new_nullary_atoms(state.get_nullary_atoms());
    for (int pred : derived_predicates) {
        new_nullary_atoms[pred] = false;
    }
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

    DBState new_state(std::move(new_relations), std::move(new_nullary_atoms));
    return new_state;
}

void StateEvaluator::apply(StateBounds &bounds) {
    // TODO: add ontology_evaluator

    axiom_evaluator.apply(bounds);
}

void StateEvaluator::resolve(StateBounds &bounds) {
    // TODO: add ontology_evaluator

    axiom_evaluator.apply(bounds);

    assert(!bounds.has_gap());
}
