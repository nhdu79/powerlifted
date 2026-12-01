; Artificial test domain for conditional effects (without forall).
; - toggle / switch-power: both conditions are evaluated in the old state,
;   so applying one effect must not trigger the other one
; - switch-power: nullary conditions
; - copy: conditions on another parameter, conditional delete
; - check: condition on a derived predicate (two axiom layers via forall)
(define (domain conditional-effects)
  (:requirements :typing :negative-preconditions :conditional-effects
                 :derived-predicates :universal-preconditions)
  (:types light room)
  (:predicates (on ?l - light) (in ?l - light ?r - room) (linked ?a ?b - light)
               (power) (alarm ?r - room) (dark ?r - room))
  (:derived (dark ?r - room)
    (forall (?l - light) (imply (in ?l ?r) (not (on ?l)))))
  (:action toggle
    :parameters (?l - light)
    :precondition (power)
    :effect (and (when (on ?l) (not (on ?l)))
                 (when (not (on ?l)) (on ?l))))
  (:action switch-power
    :parameters ()
    :precondition (and)
    :effect (and (when (power) (not (power)))
                 (when (not (power)) (power))))
  (:action copy
    :parameters (?a ?b - light)
    :precondition (linked ?a ?b)
    :effect (and (when (on ?a) (on ?b))
                 (when (not (on ?a)) (not (on ?b)))))
  (:action check
    :parameters (?r - room)
    :precondition (not (alarm ?r))
    :effect (when (dark ?r) (alarm ?r))))
