#include "../action.h"
#include "successor_generator.h"
#include "generic_negation_join_successor_generator.h"

#include "../action_schema.h"
#include "../database/table.h"
#include "../states/state.h"
#include "../task.h"

#include <algorithm>
#include <cassert>
#include <vector>

using namespace std;

GenericNegationJoinSuccessorGenerator::GenericNegationJoinSuccessorGenerator(const Task &task) : state_evaluator(task) {

    precondition_queries.reserve(task.get_action_schemas().size());
    for (const ActionSchema &a : task.get_action_schemas()) {
        vector<int> output_vars;
        for (int i = 0; i < a.get_num_external_parameters(); ++i) {
            output_vars.push_back(i);
        }
        precondition_queries.emplace_back(
            a.get_precondition(),
            a.get_equality_precondition(),
            a.get_positive_nullary_precond(),
            a.get_negative_nullary_precond(),
            a.get_parameters().size(),
            output_vars,
            task.get_static_info().get_relations()
        );
    }
}

DBState GenericNegationJoinSuccessorGenerator::generate_successor(
    const LiftedOperatorId &op,
    const ActionSchema& action,
    const DBState &state) {

    added_atoms.clear();

    StateBounds bounds(state_evaluator.fresh_copy(state));
    apply_effects(action, op.get_instantiation(), state, bounds.lower);
    state_evaluator.apply(bounds);
    assert(!bounds.has_gap());

    return std::move(bounds.lower);
}

void GenericNegationJoinSuccessorGenerator::apply_effects(const ActionSchema &action,
    const GroundAtom &tuple, const DBState &state, DBState &new_state)
{
    for (const ConditionalEffect &ce: action.get_effects()) {
        if (is_applicable(ce, tuple, state)) {
            const Atom &effect = ce.get_effect();
            if (effect.get_arguments().size() == 0) {
                int pred_idx = effect.get_predicate_symbol_idx();
                if (effect.is_negated()) {
                    new_state.set_nullary_atom(pred_idx, false);
                } else {
                    new_state.set_nullary_atom(pred_idx, true);
                    add_to_added_atoms(pred_idx, GroundAtom());
                }
            } else { // non-nullary effect atom
                GroundAtom ga = instantiate(effect, tuple);
                int pred_idx = effect.get_predicate_symbol_idx();
                assert(pred_idx == new_state.get_relations()[pred_idx].predicate_symbol);
                if (effect.is_negated()) {
                    // Remove from relation
                    new_state.remove_tuple_from_relation(ga, pred_idx);
                }
                else {
                    // tuples is an unordered_set, so insert() both adds the atom and
                    // tells us (via .second) whether it was new — no need for a prior
                    // O(n) linear std::find over the set.
                    auto insertion = new_state.insert_tuple_in_relation(ga, pred_idx);
                    if (insertion.second) {
                        // Ground atom was not already in the state: record it as added.
                        add_to_added_atoms(pred_idx, ga);
                    }
                }
            }
        }
    }
}

// TODO: check (nullary and non-nullary) mko conditions!
// TODO (later): support quantified variables in effect conditions via Query class
bool GenericNegationJoinSuccessorGenerator::is_applicable(
    const ConditionalEffect &ce, const GroundAtom &tuple, const DBState &state)
{
    for (size_t i = 0; i < ce.get_positive_nullary_cond().size(); ++i) {
        if (ce.get_positive_nullary_cond()[i]) {
            if (!state.get_nullary_atoms()[i]) {
                return false;
            }
        }
        if (ce.get_negative_nullary_cond()[i]) {
            if (state.get_nullary_atoms()[i]) {
                return false;
            }
        }
    }
    for (const Atom &cond : ce.get_condition()) {
        const GroundAtom &ga = instantiate(cond, tuple);
        const auto &tuples = state.get_relations()[cond.get_predicate_symbol_idx()].tuples;
        bool present = (tuples.find(ga) != tuples.end());
        if (present == cond.is_negated()) {
            return false;
        }
    }
    for (const Atom &cond : ce.get_equality_condition()) {
        const GroundAtom &ga = instantiate(cond, tuple);
        bool equal = ga[0] == ga[1];
        if (equal == cond.is_negated()) {
            return false;
        }
    }
    return true;
}

void GenericNegationJoinSuccessorGenerator::append_applicable_actions(
        const ActionSchema &action, const DBState &state, std::vector<LiftedOperatorId> &applicable) const
{
    const Query &q = precondition_queries[action.get_index()];
    Table instantiations = q.evaluate(state);

    for (GroundAtom &tuple : instantiations.tuples) {
        applicable.emplace_back(action.get_index(), std::move(tuple));
    }
}

std::vector<LiftedOperatorId> GenericNegationJoinSuccessorGenerator::get_applicable_actions(
        const ActionSchema &action, const DBState &state)
{
    std::vector<LiftedOperatorId> applicable;
    append_applicable_actions(action, state, applicable);
    return applicable;
}

std::vector<LiftedOperatorId> GenericNegationJoinSuccessorGenerator::get_applicable_actions(
            const std::vector<ActionSchema> &actions, const DBState &state)
{
    std::vector<LiftedOperatorId> all_applicable_actions;
    for (const ActionSchema &action : actions) {
        append_applicable_actions(action, state, all_applicable_actions);
    }
    return all_applicable_actions;
}

/**
 *    This action generates the ground atom produced by an atomic effect/condition given an instantiation of
 *    its parameters.
 *
 *    @details First, we rearrange the indices. Then, we create the atom based on whether the
 * argument is a constant or not. If it is, then we simply pass the constant value; otherwise we use
 *    the instantiation that we found.
 */
GroundAtom GenericNegationJoinSuccessorGenerator::instantiate(
    const Atom &eff, const GroundAtom &tuple)
{
    GroundAtom ground_atom;
    ground_atom.reserve(eff.get_arguments().size());
    for (const Argument &argument : eff.get_arguments()) {
        if (argument.is_constant())
            ground_atom.push_back(argument.get_index());
        else
            ground_atom.push_back(tuple[argument.get_index()]);
    }

    // Sanity check: check that all positions of the tuple were initialized
    assert(find(ground_atom.begin(), ground_atom.end(), -1) == ground_atom.end());

    return ground_atom;
}
