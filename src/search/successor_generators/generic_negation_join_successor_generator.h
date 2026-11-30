#ifndef SEARCH_GENERIC_NEGATION_JOIN_SUCCESSOR_GENERATOR_H
#define SEARCH_GENERIC_NEGATION_JOIN_SUCCESSOR_GENERATOR_H

#include "successor_generator.h"

#include "../atom.h"
#include "../structures.h"
#include "../database/query.h"
#include "../axiom_evaluator.h"

#include <unordered_map>
#include <unordered_set>
#include <vector>

class Task;

/**
 * Based on GenericJoinSuccessor, but supports negated atoms in conjunctions and
 * uses the generic Query class.
 */
class GenericNegationJoinSuccessorGenerator : public SuccessorGenerator {

public:
    explicit GenericNegationJoinSuccessorGenerator(const Task &task);

    DBState generate_successor(const LiftedOperatorId &op,
                               const ActionSchema& action,
                               const DBState &state) override;

    std::vector<LiftedOperatorId> get_applicable_actions(
            const ActionSchema &action, const DBState &state) override;

    std::vector<LiftedOperatorId> get_applicable_actions(
            const std::vector<ActionSchema> &action, const DBState &state) override;

    const AxiomEvaluator &get_axiom_evaluator() override {
        return axiom_evaluator;
    }

    static GroundAtom instantiate(const Atom &eff,
        const GroundAtom &tuple,
        const std::unordered_map<int, int> &new_objs);

    const std::vector<std::pair<int, GroundAtom>> &get_added_atoms() const override {
        return added_atoms;
    }

protected:
    AxiomEvaluator axiom_evaluator;

    // precompiled queries for preconditions, indexed by schema index
    std::vector<Query> precondition_queries;

    void apply_effects(const ActionSchema &action,
        const GroundAtom &tuple,
        const DBState &state,
        std::vector<bool> &new_nullary_atoms,
        std::vector<Relation> &new_relation,
        const std::unordered_map<int, int> &new_objs);
    
    bool is_applicable(const ConditionalEffect &ce,
        const GroundAtom &tuple,
        const DBState &state,
        const std::unordered_map<int, int> &new_objs);

    void append_applicable_actions(const ActionSchema &action,
                                   const DBState &state,
                                   std::vector<LiftedOperatorId> &out) const;
};

#endif //SEARCH_GENERIC_NEGATION_JOIN_SUCCESSOR_GENERATOR_H
