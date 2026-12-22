
#include "state_evaluator.h"

#include "../states/state.h"
#include "../task.h"

#include <cassert>

using namespace std;

StateEvaluator::StateEvaluator(const Task &task) : axiom_evaluator(task) {}

void StateEvaluator::apply(StateBounds &bounds) {
    // TODO: add ontology_evaluator

    axiom_evaluator.apply(bounds);
}

void StateEvaluator::resolve(StateBounds &bounds) {
    // TODO: add ontology_evaluator

    axiom_evaluator.apply(bounds);

    assert(!bounds.has_gap());
}
