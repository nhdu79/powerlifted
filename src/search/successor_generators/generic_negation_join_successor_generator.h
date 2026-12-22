#ifndef SEARCH_GENERIC_NEGATION_JOIN_SUCCESSOR_GENERATOR_H
#define SEARCH_GENERIC_NEGATION_JOIN_SUCCESSOR_GENERATOR_H

#include "successor_generator.h"

#include "../atom.h"
#include "../structures.h"
#include "../conditional_effect.h"
#include "../database/query.h"
#include "../state_evaluator/state_evaluator.h"

#include <unordered_map>
#include <unordered_set>
#include <vector>

class Task;

/**
 * Based on the old GenericJoinSuccessor, but supports negated atoms in conjunctions and
 * uses the generic Query class.
 */
class GenericNegationJoinSuccessorGenerator : public SuccessorGenerator {

public:
    explicit GenericNegationJoinSuccessorGenerator(const Task &task);

    std::optional<DBState> generate_successor(const LiftedOperatorId &op,
        const ActionSchema &action,
        const StateBounds &state) override;

    std::vector<LiftedOperatorId> get_applicable_actions(
        const std::vector<ActionSchema> &actions, const StateBounds &state) override;

    static GroundAtom instantiate(const Atom &eff,
        const GroundAtom &tuple);

    const std::vector<std::pair<int, GroundAtom>> &get_added_atoms() const override {
        return added_atoms;
    }

protected:
    const Task &task;
    // precompiled queries for preconditions, indexed by schema index
    std::vector<Query> precondition_queries;

    // Computes all applicable effects; returns true iff all effect conditions
    // are fully determined by the bounds.
    bool get_applicable_effects(
        const ActionSchema &action,
        const GroundAtom &tuple,
        const StateBounds &bounds,
        std::vector<const Atom *> &effects);
    
    bool is_applicable(
        const ConditionalEffect &ce,
        const GroundAtom &tuple,
        const DBState &pos,
        const DBState &neg);

    void apply_effects(
        const std::vector<const Atom *> &effects,
        const GroundAtom &tuple,
        DBState &new_state);
};

#endif //SEARCH_GENERIC_NEGATION_JOIN_SUCCESSOR_GENERATOR_H
