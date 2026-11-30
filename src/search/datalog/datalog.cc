#include "datalog.h"

#include "rules/generic_body.h"
#include "rules/product.h"
#include "rules/rule_body_base.h"

#include "transformations/action_predicate_removal.h"
#include "transformations/generate_edb.h"
#include "transformations/goal_rule.h"
#include "transformations/normal_form.h"
#include "transformations/remove_equivalent_rules.h"
#include "transformations/static_stratum.h"
#include "transformations/variable_renaming.h"

#include <iostream>
#include <memory>
#include <stack>

using namespace datalog;
using namespace std;

Datalog::Datalog(const Task &task, AnnotationGenerator annotation_generator) {

    for (auto p : task.predicates) {
        predicate_names.push_back(p.get_name());
    }
    for (auto o : task.objects) {
        object_names.push_back(o.get_name());
    }
    create_rules(task, annotation_generator);

    useful_atoms.resize(task.get_initial_state().get_relations().size());

}

Datalog::Datalog(vector<Predicate> &predicates, vector<Object> &objects, vector<std::unique_ptr<RuleBase>> rules) : rules(std::move(rules)) {
    for (auto p : predicates) {
        predicate_names.push_back(p.get_name());
    }
    for (auto o : objects) {
        object_names.push_back(o.get_name());
    }
}

void Datalog::create_rules(const Task &task, AnnotationGenerator ann) {
    for (const ActionSchema &schema : task.get_action_schemas()) {
        generate_action_rule(task, schema, ann);
        generate_action_effect_rules(task, schema, ann);
    }
}

void Datalog::generate_action_rule(const Task &task, const ActionSchema &schema,
    AnnotationGenerator &annotation_generator) {
    // Key the auxiliary predicate by schema index: the translator can emit
    // several schemas with the same name (e.g., split disjunctive
    // preconditions), and name collisions would wire all their effect rules
    // to a single action predicate.
    string action_predicate = "action-" + std::to_string(schema.get_index());
    int idx = get_next_auxiliary_predicate_idx();
    map_new_predicates_to_idx.emplace(action_predicate, idx);
    predicate_names.push_back(action_predicate);
    DatalogAtom eff(schema, idx);
    vector<DatalogAtom> body =
        get_atoms_in_rule_body(schema.get_precondition(), schema.get_positive_nullary_precond());
    // We reverse the body because this apparently has an affect in performance for some domains
    // (e.g., logistics). This was already done in the previous implementation.
    std::reverse(body.begin(), body.end());
    std::unique_ptr<Annotation> ann = annotation_generator(schema.get_index(), task);
    rules.emplace_back(make_unique<RuleBase>(schema.get_cost(), eff, RuleBody(GenericBody(std::move(body), schema.get_index())), std::move(ann)));
}

void Datalog::generate_action_effect_rules(const Task &task, const ActionSchema &schema, AnnotationGenerator &annotation_generator) {
    DatalogAtom action_atom = get_action_atom(schema);
    for (const ConditionalEffect &ce: schema.get_effects()) {
        const Atom &eff = ce.get_effect();
        if (eff.is_negated())
            continue;
        DatalogAtom effect(eff);
        std::unique_ptr<Annotation> ann = annotation_generator(-1, task);
        vector<DatalogAtom> body =
            get_atoms_in_rule_body(ce.get_condition(), ce.get_positive_nullary_cond());
        body.insert(body.begin(), action_atom);
        rules.emplace_back(make_unique<RuleBase>(
            0, eff, RuleBody(GenericBody(body, schema.get_index())), std::move(ann)
        ));
    }
}

DatalogAtom Datalog::get_action_atom(const ActionSchema &schema) {
    string action_predicate = "action-" + std::to_string(schema.get_index());
    size_t idx = map_new_predicates_to_idx[action_predicate];
    return DatalogAtom(schema, idx);
}

vector<DatalogAtom> Datalog::get_atoms_in_rule_body(const vector<Atom> &conds,
                                                    const vector<bool> &nullary_conds) const {
    vector<DatalogAtom> body;
    for (const Atom &condition : conds) {
        if (condition.is_negated())
            continue;
        body.emplace_back(DatalogAtom(condition));
    }
    for (size_t i = 0; i < nullary_conds.size(); ++i) {
        if (nullary_conds[i]) {
            body.emplace_back(DatalogAtom(Arguments(), i, false));
        }
    }
    return body;
}

void Datalog::output_rule(const RuleBase &rule) const {
    DatalogAtom effect = rule.get_effect();
    output_atom(effect);
    size_t number_conditions = rule.get_conditions().size();
    if (number_conditions == 0) {
        cout << "." << endl;
    }
    else {
        cout << " :- ";
    }
    for (const auto &condition : rule.get_conditions()) {
        --number_conditions;
        output_atom(condition);
        if (number_conditions > 0) {
            cout << ", ";
        }
        else {
            cout << " [weight: " << rule.get_weight() << ", " << rule.get_body().get_type_name() << ", index:" << rule.get_index() << "]." << endl;
        }
    }
    rule.get_body().output_variable_table();
}

void Datalog::output_atom(const DatalogAtom &atom) const {
    std::cout << predicate_names[atom.get_predicate_index()];
    output_parameters(atom.get_arguments());
}

void Datalog::output_parameters(const Arguments& v) const {
    cout << '(';
    int number_params = v.size();
    for (auto arg : v) {
        if (arg.is_object()) {
            cout << object_names[arg.get_index()];
        } else {
            cout << "?v" << arg.get_index();
        }
        if (--number_params > 0) cout << ", ";
    }
    cout << ')';
}

const std::vector<Fact> &Datalog::get_facts() {
    return facts;
}

const std::vector<Fact> &Datalog::get_permanent_edb() {
    return permanent_edb;
}

int Datalog::get_instantiation_of_variable(const Fact &rule_head, int idx) const {
    /*
     * We get a fact (rule head) and a variable index from the variable source table
     * representing the variable we want to instantiate.
     */
    const Achievers &achiever = rule_head.get_achievers();
    const RuleBase &r = *rules[achiever.get_achiever_rule_index()];
    const VariableSource &variable_table = r.get_body().get_variable_source_object_by_ref();
    if (variable_table.is_variable_found_in_body(idx)) {
        /*
         * We look at the variable source table and check if this instantiation is found in the
         * body. If it is, we simply retrieve it from the table and return the argument.
         */
        std::pair<int, int> variable_entry = variable_table.get_table()[idx];
        int atom_position = variable_table.get_position_of_atom_in_same_body_rule(variable_entry.first);
        int fact_idx = achiever.at(atom_position);
        const Fact &achiever_fact = facts[fact_idx];
        return achiever_fact.argument(variable_entry.second).get_index();
    }
    else {
        /*
         * Otherwise, we get from the variable source table through which fact we need to backchain
         * and we call this function (get_instantiation_of_variable) recursively with this atom.
         * The 'idx' value in this recursive call (second parameter) can be obtained from the variable
         * source table which, in the case of indirect access, points to the entry in the variable
         * table of the achiever that will contain the necessary variable.
         */

        //std::cout << "rule id: " << r.get_index() << std::endl << std::flush;
        std::pair<int, int> variable_entry = variable_table.get_table()[idx];
        int fact_idx = achiever.at(variable_entry.first);
        const Fact &achiever_fact = facts[fact_idx];
        return get_instantiation_of_variable(achiever_fact, variable_entry.second);
    }
}

std::vector<int> Datalog::extract_variable_instantiation_from_rule(int head, int num_params) const {
    const Fact &f = get_fact_by_index(head);
    const VariableSource &vs = rules[f.get_achiever_rule_index()]->get_body().get_variable_source_object_by_ref();
    std::vector<int> instantiation(num_params, -1);
    size_t n = vs.get_table().size();
    for (size_t i = 0; i < n; ++i) {
        int term = vs.get_term_from_table_entry_index(i);
        if (term < num_params) {
            instantiation[term] = get_instantiation_of_variable(f, i);
        }
    }
#ifndef NDEBUG
    for (int i = 0; i < num_params; ++i) {
        assert(instantiation[i] >= 0);
    }
#endif
    return instantiation;
}

void Datalog::backchain_from_goal(const Fact &goal_fact, int num_initial_facts) {
    // An index identifies an initial (EDB/state) fact iff it lies in the
    // contiguous range [0, num_initial_facts) assigned before rule firing began.

    for (auto &relation : useful_atoms) {
        relation.clear();
    }

    phmap::flat_hash_set<int> achieved_atoms;
    std::queue<int> queue;

    for (int achiever_idx : goal_fact.get_achiever_body()) {
        if (achiever_idx >= num_initial_facts) {
            queue.push(achiever_idx);
        }
    }


     while (!queue.empty()) {
         int next_achiever_idx = queue.front();
         queue.pop();
         auto is_achieved_now = achieved_atoms.insert(next_achiever_idx);
         if (!is_achieved_now.second) {
             // Previously achieved and already processed. We can skip this iteration.
             continue;
         }
         if (next_achiever_idx < num_initial_facts) {
             continue;
         }
         add_useful_atom(next_achiever_idx);
         const Fact &f = get_fact_by_index(next_achiever_idx);
         int rule_idx = f.get_achiever_rule_index();
         //std::cout << " achiever rule -> ";
         //output_rule(rules[rule_idx]);
         //std::cout << std::endl << std::flush;
         const RuleBase &rule = get_rule_by_index(rule_idx);
         rule.execute(next_achiever_idx, *this);
         for (int achiever: f.get_achiever_body()) {
             const Fact &achiever_fact = get_fact_by_index(achiever);
             //std::cout << " achiever -> ";
             //output_atom(achiever_fact);
             //std::cout << std::endl << std::flush;
             if (achiever >= num_initial_facts) {
                 queue.push(achiever);
             } else {
                 if (achiever_fact.get_cost() > 0) {
                     // If a fact in the EDB has cost > 0, it means it is a fact
                     // achieved by a rule with an empty body.
                     // TODO Problematic with zero-cost domains
                     queue.push(achiever);
                 }
             }
         }
     }
}

void Datalog::add_useful_atom(int achiever_idx) {
    const Fact &f = facts[achiever_idx];
    if (f.is_pred_symbol_new()) return;
    GroundAtom instantiation;
    for (const Term &t : f.get_arguments()) {
        instantiation.push_back(t.get_index());
    }
    useful_atoms[f.get_predicate_index()].push_back(std::move(instantiation));
}

int Datalog::get_number_of_facts() const {
    return facts.size();
}
