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

GenericNegationJoinSuccessorGenerator::GenericNegationJoinSuccessorGenerator(const Task &task) : axiom_evaluator(task) {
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
    vector<bool> new_nullary_atoms = axiom_evaluator.copy_nullary_atoms(state);
    vector<Relation> new_relation = axiom_evaluator.copy_relations(state);
    apply_effects(action, op.get_instantiation(), state, new_nullary_atoms,
        new_relation, op.get_fresh_vars_mapping());

    DBState new_state = DBState(
        std::move(new_relation),
        std::move(new_nullary_atoms),
        state.get_number_objects()+action.get_fresh_variables().size());
    
    axiom_evaluator.apply(new_state);

    return new_state;
}

void GenericNegationJoinSuccessorGenerator::apply_effects(const ActionSchema &action,
    const GroundAtom &tuple, const DBState &state, vector<bool> &new_nullary_atoms,
    vector<Relation> &new_relation, const unordered_map<int, int> &new_objs)
{
    for (const ConditionalEffect &ce: action.get_effects()) {
        if (is_applicable(ce, tuple, state, new_objs)) {
            const Atom &effect = ce.get_effect();
            if (effect.get_arguments().size() == 0) {
                int pred_idx = effect.get_predicate_symbol_idx();
                if (effect.is_negated()) {
                    new_nullary_atoms[pred_idx] = false;
                } else {
                    new_nullary_atoms[pred_idx] = true;
                    add_to_added_atoms(pred_idx, GroundAtom());
                }
            } else { // non-nullary effect atom
                GroundAtom ga = instantiate(effect, tuple, new_objs);
                int predicate_symbol_idx = effect.get_predicate_symbol_idx();
                assert(predicate_symbol_idx == new_relation[predicate_symbol_idx].predicate_symbol);
                if (effect.is_negated()) {
                    // Remove from relation
                    new_relation[predicate_symbol_idx].tuples.erase(ga);
                }
                else {
                    // tuples is an unordered_set, so insert() both adds the atom and
                    // tells us (via .second) whether it was new — no need for a prior
                    // O(n) linear std::find over the set.
                    auto insertion = new_relation[predicate_symbol_idx].tuples.insert(ga);
                    if (insertion.second) {
                        // Ground atom was not already in the state: record it as added.
                        add_to_added_atoms(predicate_symbol_idx, ga);
                    }
                }
            }
        }
    }
}

// TODO: check (nullary and non-nullary) mko conditions!
// TODO (later): support quantified variables in effect conditions via Query class
bool GenericNegationJoinSuccessorGenerator::is_applicable(
    const ConditionalEffect &ce, const GroundAtom &tuple, const DBState &state,
    const unordered_map<int, int> &new_objs)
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
        const GroundAtom &ga = instantiate(cond, tuple, new_objs);
        const auto &tuples = state.get_relations()[cond.get_predicate_symbol_idx()].tuples;
        bool present = (tuples.find(ga) != tuples.end());
        if (present == cond.is_negated()) {
            return false;
        }
    }
    for (const Atom &cond : ce.get_equality_condition()) {
        const GroundAtom &ga = instantiate(cond, tuple, new_objs);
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
    std::unordered_map<int, int> new_objs;
    int new_obj_idx = state.get_number_objects();
    for (const FreshVariable &arg : action.get_fresh_variables()) {
        new_objs[arg.get_index()] = new_obj_idx++;
    }

    const Query &q = precondition_queries[action.get_index()];
    Table instantiations = q.evaluate(state.get_relations(), state.get_nullary_atoms());

    for (GroundAtom &tuple : instantiations.tuples) {
        applicable.emplace_back(action.get_index(), std::move(tuple), new_objs);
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
    const Atom &eff, const GroundAtom &tuple, const unordered_map<int, int> &new_objs)
{
    GroundAtom ground_atom;
    ground_atom.reserve(eff.get_arguments().size());
    for (const Argument &argument : eff.get_arguments()) {
        if (!argument.is_constant())
            if (!argument.is_fresh_var())
                ground_atom.push_back(tuple[argument.get_index()]);
            else {
                assert(new_objs.count(argument.get_index()) > 0);
                ground_atom.push_back(new_objs.at(argument.get_index()));
            }
        else
            ground_atom.push_back(argument.get_index());
    }

    // Sanity check: check that all positions of the tuple were initialized
    assert(find(ground_atom.begin(), ground_atom.end(), -1) == ground_atom.end());

    return ground_atom;
}
