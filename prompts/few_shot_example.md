# Few-Shot Example

Given a context describing a hypothetical corpus of 42 units across 9
files, with a few core knots and a moderate amount of dead code, a
response with the expected depth and JSON shape looks like this:

```json
{
  "overview": [
    "The corpus contains 42 units across 9 files, with an average legacy code density of 18%.",
    "Most units fall into the MEDIUM priority tier, with a small cluster of CRITICAL units concentrated in the solver subsystem.",
    "Three units are flagged as unreachable and are strong candidates for removal before further migration work."
  ],
  "key_risks": [
    "SOLVE_MATRIX in matrix_solver.f is a core knot (CC=24, Fan_In=12): it is both internally complex and depended on by most of the numerical pipeline, so any change there carries wide blast radius.",
    "The COMMON block GRID_DATA is shared by 7 units with HIGH common-coupling risk, meaning a layout change to one unit's COMMON declaration can silently break the others.",
    "3 units are marked UNREACHABLE, including UTIL_OLD in convert_old.f90 — this may be a stale backup copy rather than confirmed dead code, so verify before deleting.",
    "12 units lack IMPLICIT NONE and also use EQUIVALENCE, combining undeclared-variable risk with memory aliasing that complicates any rename or extraction."
  ],
  "recommended_actions": [
    "Confirm and remove the 3 UNREACHABLE units (starting with UTIL_OLD) to shrink the analysis surface before further triage.",
    "Refactor SOLVE_MATRIX and the other core knots to explicit interfaces before touching their callers, given their high combined CC and Fan-In.",
    "Migrate the GRID_DATA COMMON block to explicit module variables or subroutine arguments to remove the HIGH-risk implicit coupling."
  ]
}
```
