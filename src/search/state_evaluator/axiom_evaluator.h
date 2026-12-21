#ifndef AXIOM_EVALUATOR_H
#define AXIOM_EVALUATOR_H

#include "state_bounds.h"
#include "../atom.h"
#include "../database/query.h"

class Task;

class AxiomEvaluator {
private:
    // precompiled queries for axiom bodies, indexed by axiom index
    std::vector<Query> axiom_queries;

    std::vector<Atom> axiom_heads;

    void apply_axiom(size_t axiom_idx, StateBounds &bounds) const;

    void update(DBState &state, const Atom &head, const Table &instantiations) const;

public:
    explicit AxiomEvaluator(const Task &task);

    /**
     * (Re-)compute all derived predicates in the given state.* Assumes that all derived predicates are currently empty.
     */
    void apply(StateBounds &bounds) const;
};

#endif //AXIOM_EVALUATOR_H
