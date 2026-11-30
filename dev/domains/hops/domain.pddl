; Artificial test domain: agents jump along 2-paths. The intermediate node ?mid is an
; internal (existential) parameter, so the precondition query must drop it and deduplicate.
(define (domain hops)
  (:requirements :typing :existential-preconditions)
  (:types agent node)
  (:predicates (at ?a - agent ?n - node) (edge ?x ?y - node))
  (:action hop
    :parameters (?a - agent ?from ?to - node)
    :precondition (and (at ?a ?from)
                       (exists (?mid - node) (and (edge ?from ?mid) (edge ?mid ?to))))
    :effect (and (not (at ?a ?from)) (at ?a ?to))))
