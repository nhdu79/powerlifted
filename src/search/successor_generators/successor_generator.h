#ifndef SEARCH_SUCCESSOR_GENERATOR_H
#define SEARCH_SUCCESSOR_GENERATOR_H

#include "../structures.h"
#include "../state_evaluator/state_bounds.h"

#include <utility>
#include <vector>
#include <optional>

// A few forward declarations :-)
class ActionSchema;
class DBState;
class LiftedOperatorId;
class StateEvaluator;

using StaticInformation = DBState;

/**
 * This base class implements a join-successor using the join of all positive preconditions in the
 * action schema.
 *
 * @attention Note that successor generators might change the number of generated states. This happens simply because
 * the order of the arguments produced differs depending on the order of the joins.
 *
 */
class SuccessorGenerator {

public:
    virtual ~SuccessorGenerator() = default;

    std::vector<std::pair<int, GroundAtom>> added_atoms;

    /**
     * Compute the instantiations of the given action schemas that are certainly
     * applicable in the given state bounds.
     *
     * @param actions: The action schemas
     * @param bounds: The state bounds on which we want to compute applicability
     * @return A vector of IDs representing each of them a single applicable
     * instantiation of an action schema.
     */
    virtual std::vector<LiftedOperatorId> get_applicable_actions(
        const std::vector<ActionSchema> &actions, const StateBounds &bounds) = 0;
    
    /**
     * Generate the state that results from applying the given action to the given
     * state bounds, if it is uniquely determined.
     */
    virtual std::optional<DBState> generate_successor(const LiftedOperatorId &op,
        const ActionSchema &action,
        const StateBounds &bounds) = 0;

    void add_to_added_atoms(int i, const GroundAtom & atom) {
        added_atoms.emplace_back(i, atom);
    }

    virtual const std::vector<std::pair<int, GroundAtom>> &get_added_atoms() const {
        return added_atoms;
    }

};

#endif //SEARCH_SUCCESSOR_GENERATOR_H
