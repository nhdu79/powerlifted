#ifndef AXIOM_EVALUATOR_H
#define AXIOM_EVALUATOR_H

#include "atom.h"
#include "states/state.h"
#include "task.h"
#include "database/query.h"

#include <vector>

class AxiomEvaluator {
private:
    // precompiled queries for axiom bodies, indexed by axiom index
    std::vector<Query> axiom_queries;

    std::vector<Atom> axiom_heads;

    std::vector<int> derived_predicates;
    std::vector<bool> is_derived;

    void apply_axiom(size_t axiom_idx, DBState &state) const;

public:
    explicit AxiomEvaluator(const Task &task);

    // copy all non-derived relations from a previous state
    std::vector<Relation> copy_relations(const DBState &state) const;

    // copy all nullary atoms from a previous state and reset the derived atoms
    std::vector<bool> copy_nullary_atoms(const DBState &state) const;

    /**
     * (Re-)compute all derived predicates in the given state. Assumes that all derived predicates
     * have already been cleared.
     */
    void apply(DBState &state) const;

};

#endif //AXIOM_EVALUATOR_H
