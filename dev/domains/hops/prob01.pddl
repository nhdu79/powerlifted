(define (problem hops-layered) (:domain hops)
  (:objects n0 n1 n2 n3 n4 n5 n6 n7 - node a0 a1 - agent)
  (:init (edge n0 n1) (edge n0 n2) (edge n1 n3) (edge n1 n4) (edge n2 n3) (edge n2 n4) (edge n3 n5) (edge n3 n6) (edge n4 n5) (edge n4 n6) (edge n5 n7) (edge n6 n7) (at a0 n0) (at a1 n1))
  (:goal (and (at a0 n7) (at a1 n5))))
