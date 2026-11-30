#ifndef SEARCH_DATALOG_TRANSFORMATIONS_ACTION_PREDICATE_REMOVAL_H_
#define SEARCH_DATALOG_TRANSFORMATIONS_ACTION_PREDICATE_REMOVAL_H_

#include "../datalog.h"

#include "../rules/rule_base.h"

namespace  datalog {

void Datalog::remove_action_predicates(AnnotationGenerator &annotation_generator, const Task &task) {
    std::vector<std::unique_ptr<RuleBase>> new_rules;

    for (const auto &action_rule : rules) {
        if (action_rule->get_effect().is_pred_symbol_new()) {
            // At this point, a new predicate symbol *must be* an action predicate
            RuleBase *action_rule_base = dynamic_cast<RuleBase *>(action_rule.get());
            int schema_index = ((GenericBody&)action_rule_base->get_body()).get_schema_index();
            for (auto &effect_rule : rules) {
                if (effect_rule->get_effect().is_pred_symbol_new())
                    continue;
                if (((GenericBody&)effect_rule->get_body()).get_schema_index() != schema_index)
                    continue;
                std::unique_ptr<Annotation> ann = annotation_generator(schema_index, task);
                std::vector<DatalogAtom> body(action_rule->get_conditions());
                // the effect rule always contains the action atom as the first body atom
                // (see generate_action_effect_rules in datalog.cc)
                assert(effect_rule->get_conditions()[0].get_predicate_index() == action_rule->get_effect().get_predicate_index());
                body.insert(body.end(), ++effect_rule->get_conditions().begin(), effect_rule->get_conditions().end());
                std::unique_ptr<RuleBase> new_rule = std::make_unique<RuleBase>(
                    action_rule->get_weight(),
                    effect_rule->get_effect(),
                    GenericBody{body, schema_index},
                    std::move(ann));
                new_rules.emplace_back(std::move(new_rule));
            }
        }
    }

    rules = std::move(new_rules);
}
}

#endif //SEARCH_DATALOG_TRANSFORMATIONS_ACTION_PREDICATE_REMOVAL_H_
