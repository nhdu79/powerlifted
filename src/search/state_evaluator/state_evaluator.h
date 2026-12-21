#ifndef STATE_EVALUATOR_H
#define STATE_EVALUATOR_H

#include "state_bounds.h"
#include "axiom_evaluator.h"

class StateEvaluator {
private:
    AxiomEvaluator axiom_evaluator;
    // TODO: add OntologyEvaluator

    // TODO: add mko predicates here:
    std::vector<int> derived_predicates;
    std::vector<bool> is_derived;
 
public:
    explicit StateEvaluator(const Task &task);

    // copy all non-derived relations and nullary atoms, 
    // reset all derived predicates
    DBState fresh_copy(const DBState &state) const;

    // apply ontology approximation and axioms, without calling Konclude
    void apply(StateBounds &bounds);

    // if necessary, use Konclude to resolve any gap facts
    void resolve(StateBounds &bounds);
};

#endif //STATE_EVALUATOR_H
