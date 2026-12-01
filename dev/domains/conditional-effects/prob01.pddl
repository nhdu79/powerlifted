(define (problem conditional-effects-01) (:domain conditional-effects)
  (:objects l1 l2 l3 - light r1 r2 - room)
  (:init (on l1) (in l1 r1) (in l2 r1) (in l3 r2) (linked l1 l3))
  (:goal (and (alarm r1) (on l3))))
