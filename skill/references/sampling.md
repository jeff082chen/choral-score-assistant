# The CHECKED level: risk review + fixed finite-population sample (3.0)

## What is estimated

Per part (no joint statement over parts), the unit is one (part, bar). Units with any risk - validator errors,
warnings or risk flags (chords of 3+ notes, several accidentals, seconds, head columns, tuplets, ottava ...), or a
must-resolve page-check item - are reviewed in full. The other N units form the population. The quantity bounded
is K, the number of population units with at least one substantive error: a difference from the print that
changes what the requested output says (pitch, accidental, rhythm, tie, voice, rest).

## The plan (fixed before anything is looked at)

`check.py sample --plan` freezes: policy version, content revision, scope (parts, bars), each population unit with
its content hash, the risk units, N, alpha = 0.05, the target (default 0.15), the seed and the drawn units.
n = the smallest sample size whose bound meets the target when no error is found. Units are drawn by simple
random sampling without replacement. A second plan replaces the first only with a reason; the old one stays in
the plan history, and every CHECKED manifest reports how many plans were drawn.

## The bound

With k erroneous units among the n reviewed, X ~ Hypergeometric(N, K, n) and the one-sided (1 - alpha) upper
bound is K_U = the largest K in [k, N - (n - k)] with P_K(X ≤ k) > alpha (exact test inversion; P_K(X ≤ k) falls
as K grows). The sampled errors are corrected, so the unreviewed N - n units hold at most K_U - k errors, and the
copy states (K_U - k) / (N - n) as the bound on their error rate. Coverage: for every N < 25, every n and every
true K, P(K_U ≥ K) ≥ 0.95 - computed exactly in `tests/test_v30_p0.py`, not by simulation.

Plan sizes at alpha 0.05, target 0.15: N = 40 → n = 25; 71 → 22; 120 → 20; 300 → 19; N ≤ 7 → everything.
(2.3 used n = 19 for any N with a binomial rule of three; for N = 40 that gives K_U = 4, a remaining bound of 19 %.)

## Acceptance and invalidation

Accepted when the remaining bound ≤ target. There is no top-up: drawing more after an error is found changes
the sampling distribution and the bound above no longer applies, so a rejected plan means reviewing the part
fully (FINAL). The plan is void when the population changes (bars or parts added / removed), when an UNSAMPLED
unit's content changes, or when the scope differs from the delivery. A drawn unit recorded "correct" whose
content later changed is inconsistent (it must be recorded as an error with what was corrected). Every result
cites evidence that is hashed.

## What it does not say

The bound assumes the reviewer recognises every error of the definition in a sampled unit; it is not a
probability that the copy is right, and says nothing about the risk units beyond that they were reviewed.
