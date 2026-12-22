#include "task.h"

#include "datalog/disjunctive_existential_program.h"
#include "utils/collections.h"

#include <cassert>
#include <iostream>
#include <utility>
#include <vector>
#include <algorithm>

using namespace std;

Task::Task(const string &domain_name, const string &task_name)
    : domain_name(domain_name), task_name(task_name)
{
    // Create class only with task and domain names
}

Task::~Task() = default;

void Task::add_predicate(
    string &name, int index, int arity, bool static_predicate, vector<int> &types)
{
    predicates.emplace_back(std::move(name), index, arity, static_predicate, std::move(types));
}

void Task::add_object(const string &name, int index, const vector<int> &types)
{
    objects.emplace_back(name, index, types);
}

void Task::add_type(const string &type_name) { type_names.push_back(type_name); }

void Task::create_empty_initial_state(size_t number_predicates)
{
    /*
     * Creates one empty relation for every predicate of the task in the initial
     * state.
     */
    vector<Relation> fluents, static_preds;
    for (size_t i = 0; i < predicates.size(); ++i) {
        Relation r;
        r.predicate_symbol = i;
        assert(r.tuples.empty());
        static_preds.push_back(r);
        fluents.push_back(r);
    }
    initial_state = DBState(std::move(fluents),
                            vector<bool>(predicates.size(), false));
    static_info = StaticInformation(std::move(static_preds),
                                    vector<bool>(predicates.size(), false));
}

DBState Task::fresh_copy(const DBState &state) const {

    vector<bool> new_nullary_atoms(state.get_nullary_atoms());
    for (int pred : derived_and_mko_predicates) {
        new_nullary_atoms[pred] = false;
    }

    vector<Relation> new_relations;
    new_relations.reserve(state.get_relations().size());
    int pred = 0;
    for (const Relation &rel : state.get_relations()) {
        assert(rel.predicate_symbol == pred);
        if (is_derived_or_mko[pred]) {
            new_relations.emplace_back(pred, unordered_set<GroundAtom, TupleHash>{});
        } else {
            new_relations.push_back(rel);
        }
        ++pred;
    }

    return DBState(std::move(new_relations), std::move(new_nullary_atoms));
}

void Task::dump_state(DBState s) const
{
    /*
     * Output initial state in a human readable way.
     */
    const auto& nullary_atoms = s.get_nullary_atoms();
    for (size_t j = 0; j < nullary_atoms.size(); ++j) {
        if (nullary_atoms[j])
            cout << predicates[j].get_name() << ", ";
    }
    const auto& relations = s.get_relations();
    for (size_t i = 0; i < relations.size(); ++i) {
        string relation_name = predicates[i].get_name();
        unordered_set<GroundAtom, TupleHash> tuples = relations[i].tuples;
        for (auto &tuple : tuples) {
            cout << relation_name << "(";
            for (auto obj : tuple) {
                cout << obj << ',';
                //cout << objects[obj].get_name() << ",";
            }
            cout << "), ";
        }
    }
    cout << endl;
}

void Task::dump_goal()
{
    /*
     * Output goal condition in a readable format.
     */
    for (int g : goal.positive_nullary_goals) {
        cout << predicates[g].get_name() << endl;
    }
    for (int g : goal.negative_nullary_goals) {
        cout << "Not " << predicates[g].get_name() << endl;
    }
    for (const auto &g : goal.goal) {
        if (g.is_negated()) {
            cout << "Not ";
        }
        cout << predicates[g.get_predicate_index()].get_name() << " ";
        for (int arg : g.get_arguments()) {
            cout << objects[arg].get_name() << " ";
        }
        cout << endl;
    }
}


void Task::create_goal_condition(std::vector<AtomicGoal> goals,
                                 std::unordered_set<int> nullary_goals,
                                 std::unordered_set<int> negative_nullary_goals,
                                 std::unordered_set<int> nullary_mko_goals,
                                 std::unordered_set<int> negative_nullary_mko_goals)
{
    goal = GoalCondition(std::move(goals),
                         std::move(nullary_goals),
                         std::move(negative_nullary_goals),
                         std::move(nullary_mko_goals),
                         std::move(negative_nullary_mko_goals));
}

void Task::initialize_action_schemas(std::vector<ActionSchema> &&action_list)
{
    action_schemas = std::move(action_list);
}

void Task::initialize_axiom_schemas(std::vector<AxiomSchema> &&axiom_list)
{
    axiom_schemas = std::move(axiom_list);
}

bool Task::is_goal(const DBState &state) const
{
    for (int pred : goal.positive_nullary_goals) {
        if (!state.get_nullary_atoms()[pred])
            return false;
    }
    for (int pred : goal.negative_nullary_goals) {
        if (state.get_nullary_atoms()[pred])
            return false;
    }
    for (const AtomicGoal &atomicGoal : goal.goal) {
        int goal_predicate = atomicGoal.get_predicate_index();
        const Relation &relation_at_goal_predicate = state.get_relations()[goal_predicate];

        assert(!predicates[relation_at_goal_predicate.predicate_symbol].isStaticPredicate());
        assert(goal_predicate == relation_at_goal_predicate.predicate_symbol);

        const auto it = relation_at_goal_predicate.tuples.find(atomicGoal.get_arguments());
        const auto end = relation_at_goal_predicate.tuples.end();
        if ((!atomicGoal.is_negated() && it == end) || (atomicGoal.is_negated() && it != end)) {
            return false;
        }
    }
    return true;
}

bool Task::is_trivially_unsolvable() const
{
    /*
     * Checks whether the static conditions in the goal condition are not
     * satisfied.
     *
     * This should be guaranteed by the translator. Just a safety check.
     */
    for (const AtomicGoal &atomicGoal : goal.goal) {
        int goal_predicate = atomicGoal.get_predicate_index();
        Relation relation_at_goal_predicate = static_info.get_relations()[goal_predicate];
        if (!predicates[relation_at_goal_predicate.predicate_symbol].isStaticPredicate())
            continue;
        assert(goal_predicate == relation_at_goal_predicate.predicate_symbol);

        const auto it = relation_at_goal_predicate.tuples.find(atomicGoal.get_arguments());
        const auto end = relation_at_goal_predicate.tuples.end();
        if ((!atomicGoal.is_negated() && it == end) || (atomicGoal.is_negated() && it != end)) {
            return true;
        }
    }
    return false;
}

std::vector<std::vector<int>> Task::compute_object_index() const {
    std::vector<std::vector<int>> objects_per_type(type_names.size());

    for (const Object &o:objects) {
        for (int t : o.get_types()) {
            objects_per_type[t].push_back(o.get_index());
        }
    }

    return objects_per_type;
}

void Task::collect_derived_and_mko_predicates() {
    is_derived_or_mko.assign(predicates.size(), false);
    derived_and_mko_predicates.clear();

    for (const AxiomSchema &a : axiom_schemas) {
        int pred = a.get_head().get_predicate_symbol_idx();
        derived_and_mko_predicates.push_back(pred);
        is_derived_or_mko[pred] = true;
    }
    for (const OntologyMediatedQuery &q : ontology.mko_queries) {
        // only add QUERY mko predicates that are not base predicates
        // TODO: this check can be asserted (and changed to a lookup in the ontology.vocabulary) once every mko gets a fresh predicate
        if (predicates[q.predicate].get_name().rfind("QUERY", 0) == 0) {
            derived_and_mko_predicates.push_back(q.predicate);
            is_derived_or_mko[q.predicate] = true;
        }
    }

    sort(derived_and_mko_predicates.begin(), derived_and_mko_predicates.end());
    derived_and_mko_predicates.erase(
        unique(derived_and_mko_predicates.begin(), derived_and_mko_predicates.end()),
        derived_and_mko_predicates.end());
}
