# Grounding Reference

## Fan-In risk levels

| Fan-In | Risk level |
| :--- | :--- |
| 0 | Not called — dead code or entry point |
| 1 – 4 | Low coupling |
| 5 – 9 | Moderate — changes need careful review |
| ≥ 10 | High — treat as core infrastructure |

## Complexity density (CC_SLOC = CC / SLOC_net)

| CC_SLOC | Interpretation |
| :--- | :--- |
| < 0.05 | Low density — mostly sequential code |
| 0.05 – 0.15 | Normal |
| 0.15 – 0.30 | Dense conditional logic |
| > 0.30 | Very dense — hard to follow and test |

## Core knot

A unit with both high Cyclomatic Complexity (CC) and high Fan-In is a
"core knot": complex internally and heavily depended-upon, making it the
highest-priority refactoring target. The operational threshold used by
this application is `CC >= 11` and `Fan_In >= 5`.

## UNREACHABLE false positives (generic caution)

Reachability analysis can misclassify some units as false "unreachable"
findings — for example alternative/backup copies (e.g. `_old` files),
standalone utility executables with no in-corpus caller, or units invoked
only via external entry points (Makefiles, shell scripts, test harnesses)
outside the analyzed source set. Treat UNREACHABLE counts as directional
signal, not a perfectly precise measurement, when writing about them.
