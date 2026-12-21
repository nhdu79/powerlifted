#ifndef SEARCH_KONCLUDE_ONTOLOGY_MEDIATED_QUERY_H
#define SEARCH_KONCLUDE_ONTOLOGY_MEDIATED_QUERY_H

#include "../structures.h"

#include <string>
#include <unordered_map>
#include <vector>
#include <memory>

namespace datalog {
class DisjunctiveExistentialProgram;
}

/**
 * @brief The task predicates that are ontology classes (unary) or object
 * properties (binary), and the IRIs of them and of the task's objects.
 */
struct OntologyVocabulary {
    // Task predicate name -> IRI of its class or object property.
    std::unordered_map<std::string, std::string> predicate_iris;
    // An object's IRI is object_iri_prefix + its name.
    std::string object_iri_prefix;
};

/** @brief A CQ in SPARQL
- components: one SPARQL query per connected component of the CQ.
  Each one is a SELECT of its answer variables, or an ASK if it has none.
  The CQ is split up because Konclude only answers the first component of
  a disconnected pattern.
- answer_variables: the variables (x0, x1, ...) in the order of the answer tuples.
*/
struct SparqlConjunctiveQuery {
    // A component selects its answer variables, or is an ASK if it has none.
    std::vector<std::string> components;
    // The answer variables (without "?"), in the order of the answer tuples.
    std::vector<std::string> answer_variables;
};

/**
 * @brief The query of an mko atom: the atom, up to the names of its
 * variables.
 */
struct OntologyMediatedQuery {
    int predicate;
    // Constants (object indices) and variables (numbered 0, 1, ... by first
    // occurrence); variable i is the answer variable x<i>.
    std::vector<Argument> arguments;
    std::vector<SparqlConjunctiveQuery> cqs;
};

/**
 * @brief The task's ontology (the .lifted file's ONTOLOGY section) and the
 * queries of its mko atoms (the KONCLUDE-QUERIES section).
 * Also stores the lower and upper approximating programs.
 */
struct TaskOntology {
    // The normalized ontology in OWL functional syntax; empty if the
    // translator wrote none.
    std::string path;
    OntologyVocabulary vocabulary;
    // One per mko atom up to the names of its variables, QUERY<i> atoms
    // included; an mko without a translation isn't listed.
    std::vector<OntologyMediatedQuery> mko_queries;
    // The ontology's rules, read by the parser (both empty without an
    // ontology): the lowerbound (Clipper's rewriting) and the upperbound
    // (Table 1 rules, equality axioms and UNA rules).
    std::unique_ptr<datalog::DisjunctiveExistentialProgram> lowerbound_program;
    std::unique_ptr<datalog::DisjunctiveExistentialProgram> upperbound_program;
    // Complement predicate index -> index of the predicate it complements:
    // the fresh complement concepts the lowerbound rules use (empty without
    // an ontology).
    std::unordered_map<int, int> lowerbound_complements;
};

#endif  // SEARCH_KONCLUDE_ONTOLOGY_MEDIATED_QUERY_H
